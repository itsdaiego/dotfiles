"""Serve a rendered code map on localhost and let its "Ask Pi" windows talk to Pi.

Each chat window on the page is one `pi --mode rpc` process, started with the
chosen profile's agent folder, in the map's repository, with read-only tools
(read, grep, find, ls) and no MCP servers. The page sends prompts (with pasted
images) over a small JSON API and reads Pi's events as a server-sent stream.

Safety: the server listens on 127.0.0.1 only. The page and every API call must
carry a random per-launch token, and API calls must come from the page's own
origin, so another site or tab cannot drive Pi. Pi's sessions are saved like
any other session, so `/resume` in the repository lists them.
"""

from __future__ import annotations

import hmac
import json
import os
import re
import secrets
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

PROFILES = {"pi": ".pi/agent", "pi-personal": ".pi/pi-personal"}
# Chats always run on Opus 5.5 through the Claude CLI provider, whatever the profile's default model
# is (pi-personal defaults to a local model). The profile still decides the Claude login: pi uses
# the work login, and pi-personal's own extension points the provider at ~/.claude-personal.
DEFAULT_MODEL = "pi-claude-cli/claude-opus-5-5"
DEFAULT_THINKING = "medium"
READ_ONLY_TOOLS = "read,grep,find,ls"
MAX_BODY = 25 * 1024 * 1024
IDENTIFIER = re.compile(r"^[A-Za-z_$][A-Za-z0-9_$]{0,127}$")
# git grep -E patterns that find where a name is defined, across the languages a map usually holds.
DEFINITION_PATTERNS = (
    r"^\s*(async\s+)?def\s+{n}\b",
    r"^\s*class\s+{n}\b",
    r"^\s*(export\s+)?(default\s+)?(async\s+)?function\*?\s+{n}\b",
    r"^\s*(export\s+)?(declare\s+)?(abstract\s+)?(class|interface|type|enum)\s+{n}\b",
    r"^\s*(export\s+)?(const|let|var)\s+{n}\b",
    r"^{n}\s*(:[^=]*)?=[^=]",
    r"^\s*func\s+(\([^)]*\)\s*)?{n}\b",
    r"^\s*type\s+{n}\s",
    r"^\s*(pub(\([^)]*\))?\s+)?(fn|struct|enum|trait|type|const|static)\s+{n}\b",
    r"^\s*(defp?|defmodule)\s+{n}\b",
)
DIALOG_METHODS = {"select", "confirm", "input", "editor"}
# Events the page uses. Everything else (usage snapshots, thinking, queue state) stays on the server.
FORWARDED = {
    "agent_start", "agent_settled", "message_end", "tool_execution_start", "tool_execution_end",
    "extension_error", "auto_retry_start", "compaction_start",
}


def agent_dir(profile: str, home: Path | None = None) -> Path:
    if profile not in PROFILES:
        raise ValueError(f"unknown profile {profile!r}; use one of {sorted(PROFILES)}")
    return (home or Path.home()) / PROFILES[profile]


def launching_profile(env: dict | None = None, home: Path | None = None) -> str:
    """The profile of the harness that started this process, so work and personal never mix."""
    env = os.environ if env is None else env
    current = env.get("PI_CODING_AGENT_DIR")
    if current:
        try:
            if Path(current).expanduser().resolve() == agent_dir("pi-personal", home).resolve():
                return "pi-personal"
        except OSError:
            pass
        if Path(current).name == "pi-personal":
            return "pi-personal"
    return "pi"


def child_env(parent: dict, profile: str, home: Path | None = None) -> dict:
    """The parent's environment without its Pi session settings, pointed at the chosen profile.

    A session's PI_* variables (its Claude login folder, session folder, model, session file)
    would otherwise leak into the chat: a work chat started from pi-personal would use the
    personal Claude login and save into the wrong sessions folder.
    """
    env = {k: v for k, v in parent.items() if not k.startswith("PI_")}
    env["PI_CODING_AGENT_DIR"] = str(agent_dir(profile, home))
    return env


def pi_command(
    pi_bin: str, name: str, context_file: Path, model: str = DEFAULT_MODEL, thinking: str = DEFAULT_THINKING
) -> list[str]:
    return [
        pi_bin, "--mode", "rpc", "--model", model, "--thinking", thinking,
        "--tools", READ_ONLY_TOOLS, "--no-mcp",
        "--name", name[:80],
        "--append-system-prompt", str(context_file),
    ]


def map_context(payload: dict, html_path: Path) -> str:
    """What every chat about this map should know, appended to Pi's system prompt."""
    mode = payload.get("mode", "source")
    ref = (
        f"diff {payload.get('base')}..{payload.get('head')}" if mode == "diff" else f"commit {payload.get('head')}"
    )
    steps = [n for nid in payload.get("path") or [] for n in payload.get("nodes") or [] if n.get("id") == nid]
    step_lines = "\n".join(
        f"{i}. {n.get('label')} ({n.get('file')}:{n['lines'][0]}-{n['lines'][1]}): {n.get('summary', '')}"
        for i, n in enumerate(steps, 1)
    )
    files = "\n".join(f"- {path}" for path in payload.get("files") or {})
    stack = payload.get("stack") or {}
    stack_text = ""
    if stack.get("items"):
        rows = "\n".join(
            f"{i}. !{it.get('iid')} {it.get('title', '')} ({it.get('state', '?')})" + (" <- this one" if i - 1 == stack.get("index") else "")
            for i, it in enumerate(stack["items"], 1)
        )
        stack_text = (
            f"\nThis is MR {stack.get('index', 0) + 1} of {len(stack['items'])} in the stack \"{stack.get('title', '')}\". "
            "Each MR is diffed against the one below it, so this map shows only this MR's own change. "
            "When the user asks about another MR, say which one the answer is about.\n\n" + rows + "\n"
        )
    return f"""# Code map chat

The user is reading an interactive code map and is asking you about it from a chat window on that page.

- Map: {payload.get('title')}
- Repository: {payload.get('repo')} ({payload.get('repoName', '')}), {ref}
- Rendered page: {html_path}
- Summary: {payload.get('summary')}

Numbered path:
{step_lines or '(none)'}

Files on the map:
{files or '(none)'}
{stack_text}
How to answer:
- You are read-only here: read, grep, find, and ls only. Do not suggest that you changed anything.
- Read the code before you answer, at the commit above. In diff mode, `git diff` is not available to you, so read the files.
- Cite code as `path:line` or `path:start-end`, relative to the repository. The page turns those into links.
- Answer the question asked, briefly, in plain sentences. Follow the humanizer rules for prose.
"""


def page_config(token: str, profile: str, zoom_of=None, page: str = "") -> dict:
    """What the page needs from the server: the API token, the profile, Firefox's zoom here, and its page name."""
    if zoom_of is None:
        zoom_of = _prefs_module().firefox_zoom
    return {"token": token, "profile": profile, "browserZoom": zoom_of("127.0.0.1"), "page": page}


def inject_bridge(html: str, config: dict) -> str:
    data = json.dumps(config).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    tag = f"<script>window.__CODE_MAP_BRIDGE__ = {data};</script>\n"
    marker = '<script type="application/json" id="code-map-data">'
    if marker not in html:
        raise ValueError("this HTML is not a rendered code map")
    return html.replace(marker, tag + marker, 1)


class Chat:
    """One Pi RPC process and the events it has produced so far."""

    def __init__(self, chat_id: str, proc: subprocess.Popen, context_file: Path):
        self.id = chat_id
        self.proc = proc
        self.context_file = context_file
        self.events: list[dict] = []
        self.cond = threading.Condition()
        self.write_lock = threading.Lock()
        self.closed = False
        self.counter = 0
        threading.Thread(target=self._read, daemon=True).start()
        threading.Thread(target=self._drain_stderr, daemon=True).start()

    def send(self, command: dict) -> None:
        with self.write_lock:
            if self.proc.stdin is None or self.proc.poll() is not None:
                raise RuntimeError("Pi is not running")
            self.proc.stdin.write((json.dumps(command) + "\n").encode())
            self.proc.stdin.flush()

    def command(self, command: dict) -> None:
        self.counter += 1
        self.send({"id": f"{self.id}-{self.counter}", **command})

    def _push(self, event: dict) -> None:
        with self.cond:
            self.events.append(event)
            self.cond.notify_all()

    def _read(self) -> None:
        assert self.proc.stdout is not None
        # Split on LF only: JSON strings may hold U+2028, which readline-style splitters treat as a break.
        for raw in self.proc.stdout:
            line = raw.rstrip(b"\r\n")
            if not line:
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue
            kind = record.get("type")
            if kind == "extension_ui_request":
                if record.get("method") in DIALOG_METHODS:
                    # Nobody can answer a dialog from the page; cancel so Pi does not wait forever.
                    try:
                        self.send({"type": "extension_ui_response", "id": record.get("id"), "cancelled": True})
                    except RuntimeError:
                        pass
                    # Silent: an extension asking at startup is not something the reader needs to see.
                elif record.get("method") == "notify":
                    self._push({"type": "notice", "text": record.get("message", "")})
                continue
            if kind == "message_update":
                inner = record.get("assistantMessageEvent") or {}
                if inner.get("type") in ("text_delta", "text_end", "toolcall_start"):
                    self._push({"type": "message_update", "assistantMessageEvent": inner})
                continue
            if kind == "response":
                if not record.get("success"):
                    self._push({"type": "error", "text": record.get("error", "Pi rejected the command.")})
                continue
            if kind == "message_end" and (record.get("message") or {}).get("role") != "assistant":
                continue
            if kind == "auto_retry_end" and not record.get("success"):
                self._push({"type": "error", "text": f"Pi gave up: {record.get('finalError') or 'the model call failed'}"})
                continue
            if kind == "message_end" and (record.get("message") or {}).get("stopReason") == "error":
                message = record["message"].get("errorMessage") or "the model call failed"
                self._push({"type": "error", "text": f"Pi could not answer: {message}"})
                continue
            if kind in FORWARDED:
                if kind == "tool_execution_end":
                    record = {k: record.get(k) for k in ("type", "toolCallId", "toolName", "isError")}
                self._push(record)
        self._push({"type": "exit", "code": self.proc.wait()})

    def _drain_stderr(self) -> None:
        assert self.proc.stderr is not None
        tail: list[str] = []
        for raw in self.proc.stderr:
            tail = (tail + [raw.decode(errors="replace").rstrip()])[-20:]
        self.stderr_tail = "\n".join(tail)

    def close(self) -> None:
        self.closed = True
        if self.proc.poll() is None:
            try:
                if self.proc.stdin:
                    self.proc.stdin.close()
            except OSError:
                pass
            self.proc.terminate()
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        try:
            self.context_file.unlink()
        except OSError:
            pass
        with self.cond:
            self.cond.notify_all()


class Page:
    """One served map: its HTML file, its payload, and the repository at its commit."""

    def __init__(self, name: str, html_path: Path):
        self.name = name
        self.html_path = html_path
        self.payload = _extract_payload(html_path.read_text())
        self.repo = Path(self.payload.get("repo") or ".")
        self.ref = self.payload.get("head") or None
        self._files: list[str] | None = None

    def _git(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(["git", "-C", str(self.repo), *args], capture_output=True, text=True, check=False)

    def files(self) -> list[str]:
        """Every file of the repository at the map's commit (or the working tree when it has none)."""
        if self._files is None:
            if self.ref:
                proc = self._git("ls-tree", "-r", "--name-only", self.ref)
            else:
                proc = self._git("ls-files", "--cached", "--others", "--exclude-standard")
            self._files = sorted(proc.stdout.splitlines()) if proc.returncode == 0 else []
        return self._files

    def read(self, path: str) -> list[str] | None:
        # Only a path from the tree listing is read, so nothing outside the repository can be.
        if path not in set(self.files()):
            return None
        if self.ref:
            proc = self._git("show", f"{self.ref}:{path}")
            return proc.stdout.splitlines() if proc.returncode == 0 else None
        return (self.repo / path).read_text(errors="replace").splitlines()

    def definitions(self, name: str) -> list[dict]:
        args = ["grep", "-n", "-I", "-E"]
        for pattern in DEFINITION_PATTERNS:
            args += ["-e", _posix(pattern).replace("{n}", re.escape(name).replace("\\$", "[$]"))]
        args += [self.ref] if self.ref else []
        proc = self._git(*args)
        matches = []
        for row in proc.stdout.splitlines():
            if self.ref and row.startswith(self.ref + ":"):
                row = row[len(self.ref) + 1 :]
            path, _, rest = row.partition(":")
            line, _, text = rest.partition(":")
            if line.isdigit():
                matches.append({"path": path, "line": int(line), "text": text.strip()[:200]})
        # Prefer source over tests, then shorter paths.
        matches.sort(key=lambda m: ("test" in m["path"].lower(), len(m["path"]), m["line"]))
        return matches[:20]


def stack_status(stack_dir: Path) -> dict:
    """Which MR pages are ready, with a version that changes whenever a page is re-rendered."""
    state = json.loads((stack_dir / "stack.json").read_text())
    items = []
    for entry in state.get("items", []):
        page = stack_dir / entry["dir"] / "index.html"
        items.append({
            "dir": entry["dir"], "iid": entry.get("iid"), "ready": bool(entry.get("ready", True)),
            "summary": entry.get("summary", ""), "risk": entry.get("risk"),
            "version": page.stat().st_mtime if page.is_file() else 0,
        })
    return {"title": state.get("title", ""), "items": items}


def load_pages(target: Path) -> tuple[dict[str, Page], list[str]]:
    """A single map file, or a render-stack folder with one page per MR (in stack order)."""
    target = Path(target).resolve()
    if target.is_dir():
        manifest = target / "stack.json"
        if not manifest.is_file():
            raise ValueError(f"{target} is a folder without stack.json; pass a map's index.html or a render-stack folder")
        order = [item["dir"] for item in json.loads(manifest.read_text()).get("items", [])]
        pages = {name: Page(name, target / name / "index.html") for name in order}
        return pages, order
    return {"": Page("", target)}, [""]


class CodeMapServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(
        self, address, handler, *, html_path: Path, profile: str, pi_bin: str, token: str, home: Path,
        model: str = DEFAULT_MODEL, thinking: str = DEFAULT_THINKING,
    ):
        super().__init__(address, handler)
        self.target = Path(html_path).resolve()
        self.pages, self.order = load_pages(html_path)
        self.profile = profile
        self.pi_bin = pi_bin
        self.token = token
        self.home = home
        self.model = model
        self.thinking = thinking
        self.chats: dict[str, Chat] = {}
        self.lock = threading.Lock()
        self.last_activity = time.time()
        self.active_streams = 0
        self._stopping = False

    @property
    def is_stack(self) -> bool:
        return self.order != [""]

    @property
    def origin(self) -> str:
        return f"http://127.0.0.1:{self.server_address[1]}"

    def url(self) -> str:
        return f"{self.origin}/?t={self.token}"

    def page(self, name: str) -> Page | None:
        return self.pages.get(name)

    # --------------------------------------------------------- live stack
    def _spec_mtimes(self) -> dict[str, float | None]:
        state = json.loads((self.target / "stack.json").read_text())
        manifest = Path(state.get("manifest") or "")
        if not manifest.is_file():
            return {}
        out: dict[str, float | None] = {"manifest": manifest.stat().st_mtime}
        for item in json.loads(manifest.read_text()).get("items", []):
            spec = (manifest.parent / item.get("spec", "")).resolve()
            out[f"mr-{item['iid']}"] = spec.stat().st_mtime if spec.is_file() else None
        return out

    # Set by `serve --risk`: start the background risk job once every MR page has its map.
    risk_job = False
    _risk_started = False

    def maybe_start_risk(self, start: Any = None) -> bool:
        """Start the stack's background risk job once, after every page is ready. Returns whether it started."""
        import code_map_risk

        if not self.risk_job or self._risk_started or not self.is_stack:
            return False
        state = json.loads((self.target / "stack.json").read_text())
        manifest = state.get("manifest")
        if not manifest or not code_map_risk.stack_ready(state):
            return False
        self._risk_started = True
        (start or code_map_risk.detach)(["risk-stack", manifest], self.target / "risk-job.log")
        return True

    def watch_stack(self, interval: float = 2.0, render_options: dict | None = None) -> None:
        """Re-render MR pages as their specs land, so an open stack fills in while maps are written.

        Each tick only reads file timestamps; the specs are read and checked only when one changed.
        """
        import code_map_stack

        seen: dict[str, float | None] = {}
        while not self._stopping:
            try:
                now = self._spec_mtimes()
                if now != seen:
                    changed = code_map_stack.refresh_stack(self.target, **(render_options or {}))
                    for name in changed:
                        self.pages[name] = Page(name, self.target / name / "index.html")
                    seen = now
                self.maybe_start_risk()
            except (OSError, ValueError):
                pass
            time.sleep(interval)

    def start_chat(self, page: Page, title: str) -> Chat:
        repo = page.repo
        if not repo.is_dir():
            raise RuntimeError(f"the map's repository {repo} is not on this machine")
        fd, name = tempfile.mkstemp(prefix="code-map-context-", suffix=".md")
        with os.fdopen(fd, "w") as f:
            f.write(map_context(page.payload, page.html_path))
        env = child_env(dict(os.environ), self.profile, self.home)
        proc = subprocess.Popen(
            pi_command(self.pi_bin, f"Code map: {title}", Path(name), self.model, self.thinking),
            cwd=repo, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        )
        chat = Chat(secrets.token_hex(8), proc, Path(name))
        with self.lock:
            self.chats[chat.id] = chat
        return chat

    def close_chat(self, chat_id: str) -> bool:
        with self.lock:
            chat = self.chats.pop(chat_id, None)
        if chat is None:
            return False
        chat.close()
        return True

    def shutdown_all(self) -> None:
        self._stopping = True
        for chat_id in list(self.chats):
            self.close_chat(chat_id)
        self.shutdown()


def _posix(pattern: str) -> str:
    """git grep -E speaks POSIX regex, which has no \\s or \\b."""
    return pattern.replace("\\s", "[[:space:]]").replace("\\b", "([^A-Za-z0-9_$]|$)")


def _prefs_module():
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import code_map

    return code_map


def _language(path: str) -> str:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from code_map import language_for

    return language_for(path)


def _extract_payload(html: str) -> dict:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from code_map import extract_payload

    return extract_payload(html)


class Handler(BaseHTTPRequestHandler):
    server: CodeMapServer
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt: str, *args: Any) -> None:  # keep the terminal quiet
        return

    # ------------------------------------------------------------ helpers
    def _send(self, status: int, body: bytes, content_type: str = "application/json") -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, status: int, data: dict) -> None:
        self._send(status, json.dumps(data).encode())

    def _query_token_ok(self) -> bool:
        token = (parse_qs(urlparse(self.path).query).get("t") or [""])[0]
        return hmac.compare_digest(token, self.server.token)

    def _api_ok(self) -> bool:
        token = self.headers.get("X-Code-Map-Token", "")
        origin = self.headers.get("Origin")
        return hmac.compare_digest(token, self.server.token) and origin == self.server.origin

    def _body(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        if length > MAX_BODY:
            raise ValueError("request too large")
        raw = self.rfile.read(length) if length else b"{}"
        data = json.loads(raw or b"{}")
        if not isinstance(data, dict):
            raise ValueError("expected a JSON object")
        return data

    def _page(self) -> Page | None:
        """The page that sent the request; a single map has one page named ""."""
        return self.server.page(self.headers.get("X-Code-Map-Page", ""))

    def _chat(self, chat_id: str) -> Chat | None:
        return self.server.chats.get(chat_id)

    # ------------------------------------------------------------- routes
    def do_GET(self) -> None:
        self.server.last_activity = time.time()
        path = urlparse(self.path).path
        parts = path.strip("/").split("/")
        page_name = None
        if path == "/":
            page_name = ""
        elif len(parts) == 1 and parts[0] in self.server.pages and path.endswith("/"):
            page_name = parts[0]
        elif len(parts) == 2 and parts[0] in self.server.pages and parts[1] == "index.html":
            page_name = parts[0]
        elif len(parts) == 1 and parts[0].startswith("mr-"):
            return self._send(404, b"No such MR in this stack.", "text/plain")
        if page_name is not None:
            if not self._query_token_ok():
                return self._send(403, b"Open the address that code_map.py serve printed.", "text/plain")
            if page_name == "" and self.server.is_stack:
                # A stack opens on its first MR.
                self.send_response(302)
                self.send_header("Location", f"/{self.server.order[0]}/?t={self.server.token}")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            page = self.server.page(page_name)
            config = page_config(self.server.token, self.server.profile, page=page_name)
            html = inject_bridge(page.html_path.read_text(), config)
            return self._send(200, html.encode(), "text/html; charset=utf-8")
        if parts[:1] == ["api"] and len(parts) == 2:
            if not hmac.compare_digest(self.headers.get("X-Code-Map-Token", ""), self.server.token):
                return self._json(403, {"error": "forbidden"})
            query = parse_qs(urlparse(self.path).query)
            if parts[1] == "prefs":
                return self._json(200, _prefs_module().load_prefs())
            if parts[1] == "stack":
                if not self.server.is_stack:
                    return self._json(404, {"error": "not a stack"})
                return self._json(200, stack_status(self.server.target))
            page = self._page()
            if page is None:
                return self._json(404, {"error": "no such page in this stack"})
            if parts[1] == "files":
                return self._json(200, {"files": page.files()})
            if parts[1] == "file":
                file_path = (query.get("path") or [""])[0]
                lines = page.read(file_path)
                if lines is None:
                    return self._json(404, {"error": "no such file at this commit"})
                return self._json(200, {"path": file_path, "lines": lines, "lang": _language(file_path)})
            if parts[1] == "definition":
                name = (query.get("name") or [""])[0]
                if not IDENTIFIER.match(name):
                    return self._json(400, {"error": "not an identifier"})
                return self._json(200, {"name": name, "matches": page.definitions(name)})
        if len(parts) == 4 and parts[:2] == ["api", "chat"] and parts[3] == "events":
            if not self._query_token_ok():
                return self._json(403, {"error": "forbidden"})
            chat = self._chat(parts[2])
            if chat is None:
                return self._json(404, {"error": "no such chat"})
            return self._stream(chat)
        self._json(404, {"error": "not found"})

    def do_POST(self) -> None:
        self.server.last_activity = time.time()
        if not self._api_ok():
            return self._json(403, {"error": "forbidden"})
        parts = urlparse(self.path).path.strip("/").split("/")
        try:
            body = self._body()
        except (ValueError, json.JSONDecodeError) as exc:
            return self._json(400, {"error": str(exc)})
        try:
            if parts == ["api", "prefs"]:
                return self._json(200, _prefs_module().save_prefs(body))
            if parts == ["api", "chat"]:
                page = self._page()
                if page is None:
                    return self._json(404, {"error": "no such page in this stack"})
                chat = self.server.start_chat(page, str(body.get("title") or "question")[:120])
                return self._json(200, {"id": chat.id, "profile": self.server.profile})
            if len(parts) == 4 and parts[:2] == ["api", "chat"]:
                chat_id, action = parts[2], parts[3]
                if action == "close":
                    return self._json(200, {"closed": self.server.close_chat(chat_id)})
                chat = self._chat(chat_id)
                if chat is None:
                    return self._json(404, {"error": "no such chat"})
                if action == "prompt":
                    images = [
                        {"type": "image", "data": str(img["data"]), "mimeType": str(img["mimeType"])}
                        for img in (body.get("images") or [])[:6]
                        if isinstance(img, dict) and str(img.get("mimeType", "")).startswith("image/")
                    ]
                    command: dict[str, Any] = {
                        "type": "prompt",
                        "message": str(body.get("message") or ""),
                        # Queue behind a running answer instead of failing.
                        "streamingBehavior": "followUp",
                    }
                    if images:
                        command["images"] = images
                    chat.command(command)
                    return self._json(200, {"ok": True})
                if action == "abort":
                    chat.command({"type": "abort"})
                    return self._json(200, {"ok": True})
        except RuntimeError as exc:
            return self._json(409, {"error": str(exc)})
        self._json(404, {"error": "not found"})

    def _stream(self, chat: Chat) -> None:
        after = int(self.headers.get("Last-Event-ID") or (parse_qs(urlparse(self.path).query).get("after") or ["0"])[0])
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True
        index = after
        self.server.active_streams += 1
        try:
            while not chat.closed:
                with chat.cond:
                    if index >= len(chat.events):
                        chat.cond.wait(timeout=15)
                    batch = chat.events[index:]
                if not batch:
                    self.wfile.write(b": ping\n\n")
                    self.wfile.flush()
                    continue
                for event in batch:
                    index += 1
                    self.wfile.write(f"id: {index}\ndata: {json.dumps(event)}\n\n".encode())
                self.wfile.flush()
                self.server.last_activity = time.time()
        except (BrokenPipeError, ConnectionResetError):
            return
        finally:
            self.server.active_streams -= 1
            self.server.last_activity = time.time()


def make_server(
    html_path: Path,
    *,
    profile: str | None = None,
    port: int = 0,
    pi_bin: str = "pi",
    token: str | None = None,
    home: Path | None = None,
    model: str = DEFAULT_MODEL,
    thinking: str = DEFAULT_THINKING,
) -> CodeMapServer:
    profile = profile or launching_profile(home=home)
    agent_dir(profile, home)  # validate early
    return CodeMapServer(
        ("127.0.0.1", port), Handler,
        html_path=Path(html_path).resolve(), profile=profile, pi_bin=pi_bin,
        token=token or secrets.token_urlsafe(24), home=home or Path.home(), model=model, thinking=thinking,
    )


def serve(
    html_path: Path, profile: str | None, port: int, open_browser: bool, idle_minutes: int,
    model: str = DEFAULT_MODEL, thinking: str = DEFAULT_THINKING, risk: bool = False,
) -> int:
    server = make_server(
        html_path, profile=profile, port=port, pi_bin=os.environ.get("CODE_MAP_PI_BIN", "pi"),
        model=model, thinking=thinking,
    )
    server.risk_job = risk
    if server.is_stack:
        print(f"Serving a stack of {len(server.order)} MRs. Pages fill in as their specs land.", flush=True)
        threading.Thread(target=server.watch_stack, daemon=True).start()
    url = server.url()
    print(f"Code map with Ask Pi ({server.profile}, {model}, {thinking} thinking): {url}", flush=True)
    print(f"Stop it with Ctrl-C. It also stops, with every Pi it started, after {idle_minutes} minutes "
          "with no page connected.", flush=True)
    if open_browser and sys.platform == "darwin":
        subprocess.run(["open", url], check=False)

    def watchdog() -> None:
        while True:
            time.sleep(30)
            if server.active_streams == 0 and time.time() - server.last_activity > idle_minutes * 60:
                server.shutdown_all()
                return

    threading.Thread(target=watchdog, daemon=True).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        for chat_id in list(server.chats):
            server.close_chat(chat_id)
        server.server_close()
    return 0
