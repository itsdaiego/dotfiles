"""Serve a rendered code map on localhost and let its "Ask Pi" windows talk to Pi.

Each chat window on the page is one `pi --mode rpc` process, started with the
chosen profile's agent folder, in the map's repository, with read-only tools
(read, grep, find, ls) and no MCP servers. The page sends prompts (with pasted
images) over a small JSON API and reads Pi's events as a server-sent stream.

Every map on a machine is served by one hub on a fixed port (7770, or
CODE_MAP_PORT). Its home page lists every map under /tmp/code-maps and every
map registered by `serve`, and each map keeps the address /m/<folder>/, so an
old tab still works and nobody has to keep track of a URL.

Safety: the server listens on 127.0.0.1 only and answers only requests whose
Host is 127.0.0.1 or localhost, so a rebound DNS name cannot read a page. The
page carries a random per-launch token, every API call must send it and come
from the page's own origin, so another site or tab cannot drive Pi. Pi's
sessions are saved like any other session, so `/resume` in the repository
lists them.
"""

from __future__ import annotations

import hmac
import html as html_lib
import json
import os
import re
import secrets
import shutil
import socket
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


def page_config(token: str, profile: str, zoom_of=None, page: str = "", base: str = "") -> dict:
    """What the page needs from the server: the API token, the profile, Firefox's zoom here, its page name,
    and the path prefix of its map on the hub ("" for a map served at the root)."""
    if zoom_of is None:
        zoom_of = _prefs_module().firefox_zoom
    return {"token": token, "profile": profile, "browserZoom": zoom_of("127.0.0.1"), "page": page, "base": base}


def current_page(html: str, loader: Any = None) -> str:
    """Rebuild a rendered page from its saved data with today's template, editor code, and themes.

    A map keeps the page code and palette it was rendered with, so later fixes and features would
    never reach older maps. Rebuilding at serve time gives every map the current version.
    """
    try:
        payload = _extract_payload(html)
    except (ValueError, json.JSONDecodeError):
        return html
    themes = (loader or _prefs_module().load_themes)()
    if themes:
        payload["themes"] = themes
    return _prefs_module().page_html(payload)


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
        # Open event streams and the last time a page used this chat, so an abandoned chat can be closed.
        self.streams = 0
        self.last_seen = time.time()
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


DEFAULT_HUB_PORT = 7770
HUB_VERSION = 1
# How deep under the maps folder to look for rendered maps (a stack's "out" folder is usually three deep).
SCAN_DEPTH = 4


def hub_port(env: dict | None = None) -> int:
    """The one port every map on this machine is served from, so its address never changes."""
    env = os.environ if env is None else env
    try:
        return int(env.get("CODE_MAP_PORT") or DEFAULT_HUB_PORT)
    except ValueError:
        return DEFAULT_HUB_PORT


def maps_root(env: dict | None = None) -> Path:
    env = os.environ if env is None else env
    return Path(env.get("CODE_MAP_ROOT") or "/tmp/code-maps")


def registry_path(env: dict | None = None) -> Path:
    env = os.environ if env is None else env
    return Path(env.get("CODE_MAP_REGISTRY") or Path.home() / ".config" / "code-map" / "maps.json")


def archive_root(env: dict | None = None) -> Path:
    """Where the hub keeps a copy of every map it lists. macOS clears /tmp, and this folder survives that."""
    env = os.environ if env is None else env
    return Path(env.get("CODE_MAP_ARCHIVE") or Path.home() / ".local" / "share" / "code-maps")


def map_target(path: Path) -> Path | None:
    """A rendered map's index.html, or a render-stack folder. None for anything else."""
    path = Path(path).expanduser()
    if path.is_dir():
        if (path / "stack.json").is_file():
            return path.resolve()
        if (path / "out" / "stack.json").is_file():
            return (path / "out").resolve()
        if (path / "index.html").is_file():
            return (path / "index.html").resolve()
        return None
    return path.resolve() if path.is_file() else None


def map_id(target: Path, root: Path) -> str:
    """A short, stable name for a map: its folder under the maps root, without a trailing "out"."""
    folder = target if target.is_dir() else target.parent
    try:
        parts = list(folder.resolve().relative_to(Path(root).resolve()).parts)
    except ValueError:
        parts = [folder.parent.name, folder.name] if folder.name == "out" else [folder.name]
    if len(parts) > 1 and parts[-1] == "out":
        parts = parts[:-1]
    slug = re.sub(r"[^A-Za-z0-9._-]+", "-", "-".join(parts)).strip("-.")
    return slug or "map"


def _scan(root: Path) -> list[Path]:
    """Every rendered map and stack folder under the maps root."""
    found: list[Path] = []
    if not root.is_dir():
        return found
    base_depth = len(root.parts)
    for current, dirs, files in os.walk(root):
        here = Path(current)
        if "stack.json" in files:
            found.append(here.resolve())
            dirs[:] = []
            continue
        if "index.html" in files and here != root:
            found.append((here / "index.html").resolve())
            dirs[:] = []
            continue
        if len(here.parts) - base_depth >= SCAN_DEPTH:
            dirs[:] = []
        dirs[:] = [d for d in dirs if not d.startswith(".")]
    return found


_DESCRIBED: dict[tuple[str, float], dict | None] = {}


def _repo_label(repo: str, fallback: str = "") -> str:
    """The repository's name, also for a worktree under /tmp/worktrees/<repository>/<task>."""
    parts = Path(repo).parts
    if "worktrees" in parts[:-1]:
        return parts[parts.index("worktrees") + 1]
    return fallback or Path(repo).name


def _describe(target: Path) -> dict | None:
    """Title, summary, MRs, and age of a map, cached until its file changes. None when it is not a code map."""
    try:
        if target.is_dir():
            state_file = target / "stack.json"
            stamp = state_file.stat().st_mtime
            key = (str(target), stamp)
            if key not in _DESCRIBED:
                state = json.loads(state_file.read_text())
                items = state.get("items", [])
                first = _describe(target / items[0]["dir"] / "index.html") if items else None
                _DESCRIBED[key] = {
                    "kind": "stack", "title": state.get("title") or target.name, "pages": len(items),
                    "repo": (first or {}).get("repo", ""), "mode": "diff", "summary": state.get("summary") or "",
                    "items": [
                        {
                            "dir": item["dir"], "iid": item.get("iid"), "title": item.get("title") or "",
                            "url": item.get("url") or "", "state": item.get("state") or "",
                            "summary": item.get("summary") or "", "ready": bool(item.get("ready", True)),
                        }
                        for item in items
                    ],
                }
            info = _DESCRIBED[key]
            pages = [target / item["dir"] / "index.html" for item in json.loads(state_file.read_text()).get("items", [])]
            updated = max([stamp] + [p.stat().st_mtime for p in pages if p.is_file()])
            return info and {**info, "updated": updated}
        stamp = target.stat().st_mtime
        key = (str(target), stamp)
        if key not in _DESCRIBED:
            try:
                payload = _extract_payload(target.read_text(errors="replace"))
            except Exception:
                _DESCRIBED[key] = None
            else:
                _DESCRIBED[key] = {
                    "kind": "map", "title": payload.get("title") or target.parent.name, "pages": 1,
                    "repo": _repo_label(payload.get("repo") or "", payload.get("repoName") or ""),
                    "mode": payload.get("mode", "source"),
                    "summary": payload.get("summary") or payload.get("question") or "",
                    "head": (payload.get("head") or payload.get("ref") or "")[:8], "items": [],
                }
        info = _DESCRIBED[key]
        return info and {**info, "updated": stamp}
    except (OSError, ValueError, KeyError, IndexError):
        return None


def _load_registry(registry: Path) -> dict:
    try:
        data = json.loads(Path(registry).read_text())
        if not isinstance(data.get("maps"), dict):
            return {"maps": {}, "meta": {}}
        if not isinstance(data.get("meta"), dict):
            data["meta"] = {}
        return data
    except (OSError, ValueError, AttributeError):
        return {"maps": {}, "meta": {}}


def _save_registry(registry: Path, data: dict) -> None:
    registry = Path(registry)
    registry.parent.mkdir(parents=True, exist_ok=True)
    tmp = registry.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2))
    tmp.replace(registry)


_REGISTRY_LOCK = threading.Lock()


def link_label(url: str) -> str:
    """A short name for a link: "MR 12" for a GitLab merge request, "PR 12" for a GitHub pull request."""
    for pattern, label in ((r"/merge_requests/(\d+)", "MR"), (r"/pull/(\d+)", "PR"), (r"/issues?/(\w+-?\d+)", "Issue")):
        found = re.search(pattern, url)
        if found:
            return f"{label} {found.group(1)}"
    parsed = urlparse(url)
    return parsed.netloc or url


def _update_meta(meta: dict, *, feature: str | None = None, links: list[str] | None = None) -> None:
    """Change one map's feature group and links. An empty feature removes the map's own group."""
    if feature is not None:
        if feature.strip():
            meta["feature"] = feature.strip()[:120]
        else:
            meta.pop("feature", None)
    for url in links or []:
        url = url.strip()
        if url and url not in meta.setdefault("links", []):
            meta["links"].append(url)


def register_map(
    target: Path, registry: Path, root: Path, *, profile: str | None = None, model: str | None = None,
    thinking: str | None = None, risk: bool = False, feature: str | None = None, links: list[str] | None = None,
) -> str:
    """Remember a map and how to chat about it, so the hub lists it and uses the right Pi profile."""
    resolved = map_target(Path(target))
    if resolved is None:
        raise ValueError(f"{target} is not a rendered code map or a render-stack folder")
    with _REGISTRY_LOCK:
        data = _load_registry(registry)
        maps = data["maps"]
        base = map_id(resolved, root)
        chosen, n = base, 1
        while chosen in maps and maps[chosen].get("path") != str(resolved):
            n += 1
            chosen = f"{base}-{n}"
        maps[chosen] = {
            "path": str(resolved), "profile": profile, "model": model, "thinking": thinking, "risk": bool(risk),
            "added": time.time(),
        }
        if feature or links:
            _update_meta(data["meta"].setdefault(chosen, {}), feature=feature, links=links)
        _save_registry(registry, data)
    return chosen


def set_map_meta(registry: Path, map_ids: str | list[str], *, feature: str | None = None,
                 links: list[str] | None = None) -> None:
    """Move maps to a feature group or add links to them, from `serve` or the hub's home page."""
    with _REGISTRY_LOCK:
        data = _load_registry(registry)
        for one in [map_ids] if isinstance(map_ids, str) else map_ids:
            meta = data["meta"].setdefault(one, {})
            _update_meta(meta, feature=feature, links=links)
            if not meta:
                del data["meta"][one]
        _save_registry(registry, data)


SOURCE_FILE = "source.json"


def _map_files(target: Path) -> list[tuple[Path, Path]]:
    """(source, name in the copy) for every file a map needs: its page, or a stack's state and MR pages."""
    if not target.is_dir():
        return [(target, Path("index.html"))]
    names = [Path("stack.json"), Path("index.html")]
    names += [Path(item["dir"]) / "index.html" for item in json.loads((target / "stack.json").read_text())["items"]]
    return [(target / name, name) for name in names if (target / name).is_file()]


def save_copy(entry: dict, archive: Path) -> None:
    """Copy a map's pages into the archive when they changed, so the map stays listed after /tmp is cleared."""
    folder = Path(archive) / entry["id"]
    for source, name in _map_files(Path(entry["path"])):
        copy = folder / name
        stat = source.stat()
        try:
            kept = copy.stat()
            if (kept.st_mtime, kept.st_size) == (stat.st_mtime, stat.st_size):
                continue
        except FileNotFoundError:
            pass
        copy.parent.mkdir(parents=True, exist_ok=True)
        partial = copy.with_name(copy.name + ".partial")
        shutil.copy2(source, partial)
        partial.replace(copy)
    origin = {k: entry.get(k) for k in ("path", "profile", "model", "thinking")}
    record = folder / SOURCE_FILE
    try:
        if json.loads(record.read_text()) == origin:
            return
    except (OSError, ValueError):
        pass
    record.write_text(json.dumps(origin, indent=2))


def discover_maps(root: Path, registry: Path, archive: Path | None = None) -> list[dict]:
    """Every map the hub can serve, newest first: rendered under the maps root, registered by `serve`,
    or kept in the archive after its own folder was deleted. With an archive, every live map is copied there."""
    root = Path(root)
    by_path: dict[str, dict] = {}
    taken: set[str] = set()
    data = _load_registry(registry)

    def add(target: Path, wanted: str, options: dict, archived: bool = False) -> None:
        info = _describe(target)
        if info is None:
            return
        chosen, n = wanted, 1
        while chosen in taken:
            n += 1
            chosen = f"{wanted}-{n}"
        taken.add(chosen)
        meta = data["meta"].get(chosen, {})
        group = meta.get("feature") or (info["title"] if info["kind"] == "stack" else info.get("repo")) or "Other"
        by_path[str(target)] = {
            "id": chosen, "path": str(target), **info,
            "profile": options.get("profile"), "model": options.get("model"),
            "thinking": options.get("thinking"), "risk": bool(options.get("risk")) and not archived,
            "archived": archived, "feature": meta.get("feature", ""), "group": group,
            "links": [{"label": link_label(url), "url": url} for url in meta.get("links", [])],
        }

    for reg_id, options in data["maps"].items():
        target = Path(options.get("path") or "")
        if target.exists():
            add(target, reg_id, options)
    for target in _scan(root):
        if str(target) not in by_path:
            add(target, map_id(target, root), {})
    if archive is not None:
        archive = Path(archive).resolve() if Path(archive).exists() else Path(archive)
        for entry in list(by_path.values()):
            try:
                save_copy(entry, archive)
            except (OSError, ValueError, KeyError):
                pass
        if archive.is_dir():
            for folder in sorted(archive.iterdir()):
                try:
                    origin = json.loads((folder / SOURCE_FILE).read_text())
                except (OSError, ValueError):
                    continue
                if origin.get("path") in by_path or folder.name in taken:
                    continue
                target = folder if (folder / "stack.json").is_file() else folder / "index.html"
                add(target.resolve(), folder.name, origin, archived=True)
    return sorted(by_path.values(), key=lambda m: m["updated"], reverse=True)


class Site:
    """One served map (a single page or a stack of MR pages) and the Pi settings its chats use."""

    def __init__(
        self, site_id: str, target: Path, base: str, *, profile: str, model: str, thinking: str, risk: bool = False,
    ):
        self.id = site_id
        self.target = Path(target).resolve()
        self.base = base
        self.pages, self.order = load_pages(self.target)
        self.profile = profile
        self.model = model
        self.thinking = thinking
        self.risk_job = risk
        self._risk_started = False

    @property
    def is_stack(self) -> bool:
        return self.order != [""]

    def page(self, name: str) -> Page | None:
        return self.pages.get(name)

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

    def watch_stack(self, stopping: Any, interval: float = 2.0, render_options: dict | None = None) -> None:
        """Re-render MR pages as their specs land, so an open stack fills in while maps are written.

        Each tick only reads file timestamps; the specs are read and checked only when one changed.
        """
        import code_map_stack

        seen: dict[str, float | None] = {}
        while not stopping():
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


class CodeMapServer(ThreadingHTTPServer):
    """Serves either one map at the root (`make_server`) or every map on the machine (`make_hub`)."""

    daemon_threads = True

    def __init__(
        self, address, handler, *, profile: str, pi_bin: str, token: str, home: Path,
        model: str = DEFAULT_MODEL, thinking: str = DEFAULT_THINKING, html_path: Path | None = None,
        root: Path | None = None, registry: Path | None = None, archive: Path | None = None,
    ):
        super().__init__(address, handler)
        # Without an archive (tests, one-map servers) nothing is copied out of the maps folder.
        self.archive = Path(archive) if archive else None
        self.profile = profile
        self.pi_bin = pi_bin
        self.token = token
        self.home = home
        self.model = model
        self.thinking = thinking
        self.root = Path(root) if root else maps_root()
        self.registry = Path(registry) if registry else registry_path()
        self.default_site = (
            Site("", html_path, "", profile=profile, model=model, thinking=thinking) if html_path is not None else None
        )
        self._sites: dict[str, tuple[tuple, Site]] = {}
        self._catalog: tuple[float, list[dict]] = (0.0, [])
        self.chats: dict[str, Chat] = {}
        self.lock = threading.Lock()
        self.last_activity = time.time()
        self.active_streams = 0
        self._stopping = False

    # A server built by make_server serves one map; these names keep pointing at it.
    @property
    def is_hub(self) -> bool:
        return self.default_site is None

    @property
    def target(self) -> Path:
        return self.default_site.target

    @property
    def pages(self) -> dict[str, Page]:
        return self.default_site.pages

    @property
    def order(self) -> list[str]:
        return self.default_site.order

    @property
    def is_stack(self) -> bool:
        return self.default_site is not None and self.default_site.is_stack

    def page(self, name: str) -> Page | None:
        return self.default_site.page(name)

    @property
    def risk_job(self) -> bool:
        return bool(self.default_site and self.default_site.risk_job)

    @risk_job.setter
    def risk_job(self, value: bool) -> None:
        if self.default_site is not None:
            self.default_site.risk_job = value

    def maybe_start_risk(self, start: Any = None) -> bool:
        return self.default_site.maybe_start_risk(start) if self.default_site else False

    def watch_stack(self, interval: float = 2.0, render_options: dict | None = None) -> None:
        self.default_site.watch_stack(lambda: self._stopping, interval, render_options)

    # ------------------------------------------------------------ addresses
    @property
    def port(self) -> int:
        return self.server_address[1]

    @property
    def origin(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def origins(self) -> set[str]:
        return {f"http://127.0.0.1:{self.port}", f"http://localhost:{self.port}"}

    def host_ok(self, host: str | None) -> bool:
        """Only loopback names: a rebound DNS name reaching 127.0.0.1 carries its own Host and is refused."""
        return (host or "") in {f"127.0.0.1:{self.port}", f"localhost:{self.port}"}

    def url(self) -> str:
        return f"{self.origin}/"

    def map_url(self, site_id: str) -> str:
        return f"{self.origin}/m/{site_id}/"

    # ------------------------------------------------------------ the hub's maps
    def catalog(self, max_age: float = 2.0) -> list[dict]:
        stamp, maps = self._catalog
        if time.time() - stamp > max_age:
            maps = discover_maps(self.root, self.registry, self.archive)
            self._catalog = (time.time(), maps)
        return maps

    def site(self, site_id: str) -> Site | None:
        if not self.is_hub:
            return None
        entry = next((m for m in self.catalog() if m["id"] == site_id), None)
        if entry is None:
            entry = next((m for m in self.catalog(max_age=0) if m["id"] == site_id), None)
        if entry is None:
            return None
        target = Path(entry["path"])
        settings = (
            entry.get("profile") or self.profile, entry.get("model") or self.model,
            entry.get("thinking") or self.thinking, entry.get("risk"),
        )
        # A single map is reloaded when it is re-rendered; a stack's own watcher keeps its pages fresh.
        key = (str(target), settings, None if target.is_dir() else entry["updated"])
        with self.lock:
            cached = self._sites.get(site_id)
            if cached and cached[0] == key:
                return cached[1]
        try:
            site = Site(
                site_id, target, f"/m/{site_id}", profile=settings[0], model=settings[1], thinking=settings[2],
                risk=bool(settings[3]),
            )
        except (OSError, ValueError, KeyError):
            return None
        with self.lock:
            previous = self._sites.get(site_id)
            self._sites[site_id] = (key, site)
        # A saved copy has no specs left to re-render from, so it gets no watcher.
        live = not entry.get("archived")
        if live and site.is_stack and not (previous and previous[1].target == site.target and previous[1].is_stack):
            threading.Thread(target=site.watch_stack, args=(lambda: self._stopping,), daemon=True).start()
        return site

    # ------------------------------------------------------------ chats
    def start_chat(self, site: Site, page: Page, title: str) -> Chat:
        repo = page.repo
        if not repo.is_dir():
            raise RuntimeError(f"the map's repository {repo} is not on this machine")
        fd, name = tempfile.mkstemp(prefix="code-map-context-", suffix=".md")
        with os.fdopen(fd, "w") as f:
            f.write(map_context(page.payload, page.html_path))
        env = child_env(dict(os.environ), site.profile, self.home)
        proc = subprocess.Popen(
            pi_command(self.pi_bin, f"Code map: {title}", Path(name), site.model, site.thinking),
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

    def close_idle_chats(self, idle_seconds: float, now: float | None = None) -> list[str]:
        """Stop the Pi of every chat no page has watched for a while. The server itself keeps running."""
        now = time.time() if now is None else now
        idle = [cid for cid, chat in list(self.chats.items()) if chat.streams == 0 and now - chat.last_seen > idle_seconds]
        for chat_id in idle:
            self.close_chat(chat_id)
        return idle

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


def _ago(seconds: float) -> str:
    seconds = max(0, int(seconds))
    for size, unit in ((86400, "day"), (3600, "hour"), (60, "minute")):
        if seconds >= size:
            n = seconds // size
            return f"{n} {unit}{'s' if n != 1 else ''} ago"
    return "just now"


def _group_maps(maps: list[dict]) -> list[tuple[str, list[dict]]]:
    """Maps by group, the group with the newest map first, and the newest map first inside each group."""
    groups: dict[str, list[dict]] = {}
    for m in sorted(maps, key=lambda m: m["updated"], reverse=True):
        groups.setdefault(m.get("group") or "Other", []).append(m)
    return list(groups.items())


def _hub_card(m: dict, now: float) -> str:
    esc = html_lib.escape
    kind = (f"stack · {m['pages']} MR{'' if m['pages'] == 1 else 's'}" if m["kind"] == "stack"
            else f"{m.get('mode', 'map')} map")
    chips = [f'<span class="chip kind">{esc(kind)}</span>']
    if m.get("repo"):
        chips.append(f'<span class="chip">{esc(m["repo"])}</span>')
    if m.get("head"):
        chips.append(f'<span class="chip mono">{esc(m["head"])}</span>')
    if m.get("archived"):
        chips.append('<span class="chip saved" title="The original folder is gone. This is the copy the hub kept.">'
                     "saved copy</span>")
    stamp = time.strftime("%Y-%m-%d %H:%M", time.localtime(m["updated"]))
    chips.append(f'<span class="chip when" title="{stamp}">{_ago(now - m["updated"])}</span>')
    links = "".join(
        f'<a class="ext" href="{esc(link["url"])}" target="_blank" rel="noopener">{esc(link["label"])} ↗</a>'
        for link in m.get("links") or []
    )
    search = [m.get("title"), m.get("summary"), m.get("repo"), m.get("id"), m.get("group"), m.get("path")]
    mrs = ""
    if m.get("items"):
        rows = []
        for item in m["items"]:
            search += [item.get("title"), item.get("summary"), str(item.get("iid") or "")]
            name = item.get("title") or item["dir"]
            ext = (f'<a class="ext" href="{esc(item["url"])}" target="_blank" rel="noopener">MR {esc(str(item["iid"]))} ↗</a>'
                   if item.get("url") else "")
            state = f'<span class="chip">{esc(item["state"])}</span>' if item.get("state") else ""
            pending = "" if item.get("ready", True) else '<span class="chip">being written</span>'
            summary = f'<p class="mr-sum">{esc(item["summary"])}</p>' if item.get("summary") else ""
            rows.append(
                f'<li><div class="mr-line"><a class="mr-map" href="/m/{esc(m["id"])}/{esc(item["dir"])}/">{esc(name)}</a>'
                f"{state}{pending}{ext}</div>{summary}</li>"
            )
        mrs = f'<details class="mrs" open><summary>MRs in this stack</summary><ol>{"".join(rows)}</ol></details>'
    summary = f'<p class="summary">{esc(m["summary"])}</p>' if m.get("summary") else ""
    haystack = " ".join(str(s) for s in search if s).lower()
    return (
        f'<article class="card" data-id="{esc(m["id"])}" data-search="{esc(haystack)}">'
        f'<div class="top"><a class="title" href="/m/{esc(m["id"])}/">{esc(m["title"])}</a>{"".join(chips)}</div>'
        f"{summary}{mrs}"
        f'<div class="actions">{links}<button class="move" type="button">Move to group…</button>'
        f'<button class="add-link" type="button">Add link…</button></div></article>'
    )


def hub_page(maps: list[dict], origin: str, now: float | None = None, token: str = "",
             archive: Path | None = None) -> str:
    """The hub's home page: every map on this machine, grouped by feature, each at an address that never changes."""
    now = time.time() if now is None else now
    esc = html_lib.escape
    sections = []
    for name, members in _group_maps(maps):
        ids = " ".join(m["id"] for m in members)
        cards = "\n".join(_hub_card(m, now) for m in members)
        count = f"{len(members)} map{'' if len(members) == 1 else 's'} · updated {_ago(now - members[0]['updated'])}"
        sections.append(
            f'<section class="group" data-group="{esc(name)}" data-ids="{esc(ids)}">'
            f'<header><h2>{esc(name)}</h2><span class="count">{esc(count)}</span>'
            f'<button class="rename" type="button">Rename group…</button></header>{cards}</section>'
        )
    body = "\n".join(sections) or '<p class="empty">No maps yet. Render one with <code>code_map.py render</code>.</p>'
    kept = f" Copies are kept in <code>{esc(str(archive))}</code>, so a map stays here after /tmp is cleared." if archive else ""
    return f"""<!doctype html>
<html><head><meta charset="utf-8"><title>Code maps</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
:root {{ color-scheme: dark; --bg:#0d0d0d; --bg1:#161616; --bg2:#1f1f1f; --line:#2a2a2a; --fg:#d6cfc2;
  --muted:#8a8478; --dim:#5f5a52; --accent:#cc6648; }}
@media (prefers-color-scheme: light) {{
  :root {{ color-scheme: light; --bg:#f7f5f0; --bg1:#ffffff; --bg2:#efebe3; --line:#ddd6c8; --fg:#2b2823;
    --muted:#6f685c; --dim:#9a9284; --accent:#b4502f; }}
}}
* {{ box-sizing: border-box; }}
body {{ margin:0; background:var(--bg); color:var(--fg); font:15px/1.5 -apple-system, "SF Pro Text", system-ui, sans-serif; }}
main {{ max-width: 1100px; margin: 0 auto; padding: 40px 24px 80px; }}
h1 {{ font-size: 24px; margin: 0 0 4px; }}
.sub {{ color: var(--muted); margin: 0 0 20px; }}
code, .mono {{ font-family: "SF Mono", Menlo, monospace; font-size: 12.5px; }}
input[type=search] {{ width:100%; padding:10px 12px; margin-bottom:24px; background:var(--bg1); color:var(--fg);
  border:1px solid var(--line); border-radius:8px; font:inherit; }}
input[type=search]:focus {{ outline:none; border-color:var(--accent); }}
.group {{ margin: 0 0 32px; }}
.group > header {{ display:flex; align-items:baseline; gap:12px; padding:0 4px 8px; border-bottom:1px solid var(--line);
  margin-bottom:10px; }}
.group h2 {{ font-size:17px; margin:0; }}
.count {{ color:var(--muted); font-size:13px; flex:1; }}
.card {{ background:var(--bg1); border:1px solid var(--line); border-radius:10px; padding:14px 16px; margin:0 0 10px; }}
.top {{ display:flex; flex-wrap:wrap; align-items:center; gap:6px 8px; }}
.title {{ font-weight:600; font-size:16px; color:var(--fg); text-decoration:none; margin-right:4px; }}
.title:hover, .mr-map:hover {{ color:var(--accent); text-decoration:underline; }}
.chip {{ font-size:12px; color:var(--muted); background:var(--bg2); border-radius:999px; padding:1px 8px; white-space:nowrap; }}
.chip.kind {{ color:var(--accent); }}
.chip.saved {{ border:1px dashed var(--dim); background:none; }}
.summary {{ margin:8px 0 0; color:var(--fg); opacity:.9; display:-webkit-box; -webkit-line-clamp:4; -webkit-box-orient:vertical;
  overflow:hidden; }}
.mrs {{ margin:10px 0 0; }}
.mrs summary {{ cursor:pointer; color:var(--muted); font-size:13px; }}
.mrs ol {{ margin:8px 0 0; padding-left:22px; }}
.mrs li {{ margin:0 0 8px; }}
.mr-line {{ display:flex; flex-wrap:wrap; align-items:center; gap:4px 8px; }}
.mr-map {{ color:var(--fg); text-decoration:none; font-weight:500; }}
.mr-sum {{ margin:2px 0 0; color:var(--muted); font-size:13.5px; display:-webkit-box; -webkit-line-clamp:2;
  -webkit-box-orient:vertical; overflow:hidden; }}
.actions {{ display:flex; flex-wrap:wrap; align-items:center; gap:8px; margin-top:10px; }}
.ext {{ color:var(--accent); text-decoration:none; font-size:13px; }}
.ext:hover {{ text-decoration:underline; }}
button {{ font:inherit; font-size:12.5px; color:var(--muted); background:none; border:1px solid var(--line); border-radius:6px;
  padding:2px 8px; cursor:pointer; }}
button:hover {{ color:var(--fg); border-color:var(--muted); }}
.actions button {{ opacity:0; transition:opacity .1s; }}
.card:hover .actions button, .actions button:focus {{ opacity:1; }}
.empty {{ color:var(--muted); }}
</style></head>
<body><main>
<h1>Code maps</h1>
<p class="sub">Every map on this machine, grouped by feature. This address stays the same:
<code>{esc(origin)}/</code>.{kept}</p>
<input id="q" type="search" placeholder="Filter by title, summary, MR, repository, or group" autofocus>
<div id="maps">
{body}
</div>
</main>
<script>
const TOKEN = {json.dumps(token)};
const q = document.getElementById("q");
q.addEventListener("input", () => {{
  const words = q.value.toLowerCase().split(/\\s+/).filter(Boolean);
  for (const group of document.querySelectorAll(".group")) {{
    let shown = 0;
    for (const card of group.querySelectorAll(".card")) {{
      card.hidden = !words.every((w) => card.dataset.search.includes(w) || group.dataset.group.toLowerCase().includes(w));
      if (!card.hidden) shown++;
    }}
    group.hidden = shown === 0;
  }}
}});
async function save(body) {{
  const r = await fetch("/api/hub/meta", {{ method: "POST",
    headers: {{ "Content-Type": "application/json", "X-Code-Map-Token": TOKEN }}, body: JSON.stringify(body) }});
  if (!r.ok) {{ alert("Could not save: " + ((await r.json().catch(() => ({{}}))).error || r.statusText)); return; }}
  location.reload();
}}
document.addEventListener("click", (e) => {{
  const group = e.target.closest(".group");
  const card = e.target.closest(".card");
  if (e.target.matches(".rename")) {{
    const name = prompt("Group name for every map in this group (empty to undo):", group.dataset.group);
    if (name !== null) save({{ ids: group.dataset.ids.split(" "), feature: name }});
  }} else if (e.target.matches(".move")) {{
    const name = prompt("Move this map to the group (empty to undo):", group.dataset.group);
    if (name !== null) save({{ ids: [card.dataset.id], feature: name }});
  }} else if (e.target.matches(".add-link")) {{
    const url = prompt("Link to add (an MR, a ticket, a doc):", "https://");
    if (url && url.startsWith("http") && url !== "https://") save({{ ids: [card.dataset.id], links: [url] }});
  }}
}});
</script>
</body></html>
"""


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

    def _redirect(self, location: str) -> None:
        self.send_response(302)
        self.send_header("Location", location)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _query_token_ok(self) -> bool:
        token = (parse_qs(urlparse(self.path).query).get("t") or [""])[0]
        return hmac.compare_digest(token, self.server.token)

    def _header_token_ok(self) -> bool:
        return hmac.compare_digest(self.headers.get("X-Code-Map-Token", ""), self.server.token)

    def _api_ok(self) -> bool:
        return self._header_token_ok() and self.headers.get("Origin") in self.server.origins()

    def _body(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        if length > MAX_BODY:
            raise ValueError("request too large")
        raw = self.rfile.read(length) if length else b"{}"
        data = json.loads(raw or b"{}")
        if not isinstance(data, dict):
            raise ValueError("expected a JSON object")
        return data

    def _chat(self, chat_id: str) -> Chat | None:
        return self.server.chats.get(chat_id)

    def _route(self, path: str) -> tuple[Site | None, str | None]:
        """Split `/m/<id>/rest` into its map and the rest. A one-map server keeps its map at the root."""
        if path == "/m" or path.startswith("/m/"):
            segments = path.split("/")
            if len(segments) < 3 or not segments[2]:
                return None, None
            return self.server.site(segments[2]), "/" + "/".join(segments[3:])
        if self.server.is_hub:
            # A map rendered before the hub existed calls /api/... at the root; its page address says which map.
            referer = urlparse(self.headers.get("Referer") or "")
            if referer.netloc and self.server.host_ok(referer.netloc) and referer.path.startswith("/m/"):
                segments = referer.path.split("/")
                if len(segments) > 2 and segments[2]:
                    return self.server.site(segments[2]), path
            return None, path
        return self.server.default_site, path

    # ------------------------------------------------------------- routes
    def do_GET(self) -> None:
        self.server.last_activity = time.time()
        if not self.server.host_ok(self.headers.get("Host")):
            return self._send(403, b"Open this page from 127.0.0.1 or localhost.", "text/plain")
        url = urlparse(self.path)
        if self.server.is_hub:
            if url.path == "/":
                html = hub_page(self.server.catalog(max_age=0), self.server.origin, token=self.server.token,
                                archive=self.server.archive)
                return self._send(200, html.encode(), "text/html; charset=utf-8")
            if url.path == "/api/hub":
                return self._json(200, {"hub": True, "version": HUB_VERSION, "port": self.server.port})
            if url.path == "/api/maps":
                return self._json(200, {"maps": self.server.catalog(max_age=0)})
            segments = url.path.split("/")
            if len(segments) == 3 and segments[1] == "m" and segments[2]:
                # /m/<id> without its slash: relative links on the page need the slash.
                return self._redirect(url.path + "/")
        site, rest = self._route(url.path)
        if rest is None or (site is None and not rest.startswith("/api/")):
            return self._send(404, b"No such map. The list of maps is at /.", "text/plain")
        parts = rest.strip("/").split("/")
        if self.server.is_hub and site is not None and not url.path.startswith("/m/") and not rest.startswith("/api/"):
            # An older stack page links to /mr-N/ at the root; send it to that MR under its map.
            return self._redirect(f"{site.base}/{parts[0]}/" if parts[0] in site.pages else "/")
        if site is not None:
            page_name = None
            if rest == "/":
                page_name = ""
            elif len(parts) == 1 and parts[0] in site.pages and rest.endswith("/"):
                page_name = parts[0]
            elif len(parts) == 2 and parts[0] in site.pages and parts[1] == "index.html":
                page_name = parts[0]
            elif len(parts) == 1 and parts[0].startswith("mr-"):
                return self._send(404, b"No such MR in this stack.", "text/plain")
            if page_name is not None:
                if page_name == "" and site.is_stack:
                    # A stack opens on its first MR.
                    return self._redirect(f"{site.base}/{site.order[0]}/")
                page = site.page(page_name)
                config = page_config(self.server.token, site.profile, page=page_name, base=site.base)
                html = inject_bridge(current_page(page.html_path.read_text()), config)
                return self._send(200, html.encode(), "text/html; charset=utf-8")
        if parts[:1] == ["api"] and len(parts) == 2:
            if not self._header_token_ok():
                return self._json(403, {"error": "forbidden"})
            query = parse_qs(url.query)
            if parts[1] == "prefs":
                return self._json(200, _prefs_module().load_prefs())
            if site is None:
                return self._json(404, {"error": "no such map"})
            if parts[1] == "stack":
                if not site.is_stack:
                    return self._json(404, {"error": "not a stack"})
                return self._json(200, stack_status(site.target))
            page = site.page(self.headers.get("X-Code-Map-Page", ""))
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
        if not self.server.host_ok(self.headers.get("Host")) or not self._api_ok():
            return self._json(403, {"error": "forbidden"})
        site, rest = self._route(urlparse(self.path).path)
        if rest is None:
            return self._json(404, {"error": "no such map"})
        parts = rest.strip("/").split("/")
        try:
            body = self._body()
        except (ValueError, json.JSONDecodeError) as exc:
            return self._json(400, {"error": str(exc)})
        try:
            if parts == ["api", "prefs"]:
                return self._json(200, _prefs_module().save_prefs(body))
            if self.server.is_hub and site is None and parts == ["api", "hub", "meta"]:
                known = {m["id"] for m in self.server.catalog(max_age=0)}
                ids = [str(i) for i in body.get("ids") or [] if str(i) in known]
                if not ids:
                    return self._json(404, {"error": "no such map"})
                feature = body.get("feature")
                set_map_meta(self.server.registry, ids, feature=None if feature is None else str(feature),
                             links=[str(u) for u in body.get("links") or [] if str(u).startswith("http")])
                self.server._catalog = (0.0, [])
                return self._json(200, {"ok": True, "ids": ids})
            if parts == ["api", "chat"]:
                page = site.page(self.headers.get("X-Code-Map-Page", "")) if site else None
                if page is None:
                    return self._json(404, {"error": "no such page in this stack"})
                chat = self.server.start_chat(site, page, str(body.get("title") or "question")[:120])
                return self._json(200, {"id": chat.id, "profile": site.profile})
            if len(parts) == 4 and parts[:2] == ["api", "chat"]:
                chat_id, action = parts[2], parts[3]
                if action == "close":
                    return self._json(200, {"closed": self.server.close_chat(chat_id)})
                chat = self._chat(chat_id)
                if chat is None:
                    return self._json(404, {"error": "no such chat"})
                chat.last_seen = time.time()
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
        chat.streams += 1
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
            chat.streams -= 1
            chat.last_seen = time.time()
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
    """A server for one map (or one stack folder) at the root. `serve` uses the hub instead."""
    profile = profile or launching_profile(home=home)
    agent_dir(profile, home)  # validate early
    return CodeMapServer(
        ("127.0.0.1", port), Handler,
        html_path=Path(html_path).resolve(), profile=profile, pi_bin=pi_bin,
        token=token or secrets.token_urlsafe(24), home=home or Path.home(), model=model, thinking=thinking,
    )


def make_hub(
    *,
    port: int | None = None,
    root: Path | None = None,
    registry: Path | None = None,
    profile: str | None = None,
    pi_bin: str = "pi",
    token: str | None = None,
    home: Path | None = None,
    model: str = DEFAULT_MODEL,
    thinking: str = DEFAULT_THINKING,
    archive: Path | None = None,
) -> CodeMapServer:
    """The machine's one code map server: every map under the maps root, every registered map, and every
    map kept in the archive."""
    profile = profile or launching_profile(home=home)
    agent_dir(profile, home)
    return CodeMapServer(
        ("127.0.0.1", hub_port() if port is None else port), Handler,
        profile=profile, pi_bin=pi_bin, token=token or secrets.token_urlsafe(24), home=home or Path.home(),
        model=model, thinking=thinking, root=root, registry=registry, archive=archive,
    )


def port_holder(port: int) -> str | None:
    """None when the port is free on 127.0.0.1, otherwise what holds it (from lsof when it can tell)."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            probe.bind(("127.0.0.1", port))
            return None
        except OSError:
            pass
    try:
        out = subprocess.run(["lsof", "-nP", f"-iTCP:{port}", "-sTCP:LISTEN", "-Fpc"],
                             capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.SubprocessError):
        out = ""
    pid = next((line[1:] for line in out.splitlines() if line.startswith("p")), "")
    command = next((line[1:] for line in out.splitlines() if line.startswith("c")), "")
    return f"{command} (pid {pid})" if pid else "another program"


def hub_alive(port: int, timeout: float = 1.0) -> bool:
    """Whether a code map hub already answers on this port."""
    import http.client

    try:
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
        conn.request("GET", "/api/hub")
        resp = conn.getresponse()
        data = json.loads(resp.read() or b"{}") if resp.status == 200 else {}
        conn.close()
        return bool(data.get("hub"))
    except (OSError, ValueError):
        return False


HUB_LABEL = "com.daiego.code-map-hub"


def _hub_plist_path() -> Path:
    return Path.home() / "Library" / "LaunchAgents" / f"{HUB_LABEL}.plist"


def hub_plist(script: Path, python: str, port: int, path_env: str, log: Path) -> dict:
    """A login agent that starts the hub at login, so the home page answers before any session runs serve."""
    return {
        "Label": HUB_LABEL,
        "ProgramArguments": [python, str(script), "serve", "--foreground", "--no-open", "--port", str(port)],
        "EnvironmentVariables": {"PATH": path_env},
        "RunAtLoad": True,
        "KeepAlive": {"SuccessfulExit": False},
        "ThrottleInterval": 30,
        "StandardOutPath": str(log),
        "StandardErrorPath": str(log),
    }


def hub_install(script: Path, port: int) -> Path:
    """Write and load the login agent. The agent runs this script, so it must not live in a temporary worktree."""
    import plistlib

    script = Path(script).resolve()
    if any(script.is_relative_to(folder) for folder in (Path("/tmp"), Path("/private/tmp"))):
        raise ValueError(f"{script} is in a temporary folder; install the hub from the primary checkout")
    if hub_alive(port):
        # Hand the port to the agent: stop the hub that a session started.
        holder = subprocess.run(["lsof", "-nP", f"-iTCP:{port}", "-sTCP:LISTEN", "-t"],
                                capture_output=True, text=True).stdout.split()
        for pid in holder:
            subprocess.run(["kill", pid], check=False)
        deadline = time.time() + 5
        while hub_alive(port, timeout=0.3) and time.time() < deadline:
            time.sleep(0.2)
    log = registry_path().parent / "hub.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    plist_path = _hub_plist_path()
    plist_path.parent.mkdir(parents=True, exist_ok=True)
    with plist_path.open("wb") as out:
        plistlib.dump(hub_plist(script, sys.executable, port, os.environ.get("PATH", "/usr/bin:/bin"), log), out)
    domain = f"gui/{os.getuid()}"
    subprocess.run(["launchctl", "bootout", domain, str(plist_path)], capture_output=True)
    subprocess.run(["launchctl", "bootstrap", domain, str(plist_path)], check=True)
    return plist_path


def hub_command(action: str, port: int) -> int:
    """`code_map.py hub install|uninstall|status`: manage the login agent that keeps the hub running."""
    plist_path = _hub_plist_path()
    domain = f"gui/{os.getuid()}"
    if action == "install":
        try:
            hub_install(Path(__file__).resolve().parent / "code_map.py", port)
        except ValueError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
        deadline = time.time() + 10
        while not hub_alive(port, timeout=0.5) and time.time() < deadline:
            time.sleep(0.3)
        ok = hub_alive(port)
        print(f"Installed {HUB_LABEL} ({plist_path}). The hub starts at login on http://127.0.0.1:{port}/"
              + ("" if ok else f" but does not answer yet; see {registry_path().parent / 'hub.log'}"))
        return 0 if ok else 1
    if action == "uninstall":
        subprocess.run(["launchctl", "bootout", domain, str(plist_path)], capture_output=True)
        plist_path.unlink(missing_ok=True)
        print(f"Removed {HUB_LABEL}. The hub now starts only when serve runs. Saved maps are kept.")
        return 0
    loaded = subprocess.run(["launchctl", "print", f"{domain}/{HUB_LABEL}"], capture_output=True).returncode == 0
    print(f"login agent: {'loaded' if loaded else 'not installed'} ({plist_path})")
    print(f"hub on http://127.0.0.1:{port}/: {'answering' if hub_alive(port) else 'not running'}")
    holder = None if hub_alive(port) else port_holder(port)
    if holder:
        print(f"port {port} is taken by {holder}")
    return 0


def _start_hub_in_background(port: int, idle_minutes: int, log: Path) -> bool:
    """Start the hub as its own process, so it outlives the session that asked for it."""
    log.parent.mkdir(parents=True, exist_ok=True)
    script = Path(__file__).resolve().parent / "code_map.py"
    with open(log, "ab") as out:
        subprocess.Popen(
            [sys.executable, str(script), "serve", "--foreground", "--no-open",
             "--port", str(port), "--idle-minutes", str(idle_minutes)],
            stdin=subprocess.DEVNULL, stdout=out, stderr=out, start_new_session=True,
        )
    deadline = time.time() + 10
    while time.time() < deadline:
        if hub_alive(port, timeout=0.5):
            return True
        time.sleep(0.2)
    return False


def serve(
    html_path: Path | None, profile: str | None, port: int, open_browser: bool, idle_minutes: int,
    model: str = DEFAULT_MODEL, thinking: str = DEFAULT_THINKING, risk: bool = False, foreground: bool = False,
    feature: str | None = None, links: list[str] | None = None,
) -> int:
    """Make the map reachable on this machine's fixed port, starting the hub when nothing serves it yet."""
    port = port or hub_port()
    root, registry = maps_root(), registry_path()
    site_id = None
    if html_path is not None:
        try:
            site_id = register_map(
                Path(html_path), registry, root, profile=profile or launching_profile(),
                model=model, thinking=thinking, risk=risk, feature=feature, links=links,
            )
        except ValueError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
    url = f"http://127.0.0.1:{port}/" + (f"m/{site_id}/" if site_id else "")

    def announce() -> None:
        print(f"Code map: {url}", flush=True)
        print(f"Every map on this machine: http://127.0.0.1:{port}/", flush=True)
        if open_browser and sys.platform == "darwin":
            subprocess.run(["open", url], check=False)

    if hub_alive(port):
        announce()
        return 0
    holder = port_holder(port)
    if holder is not None:
        print(f"error: port {port} is taken by {holder}, which is not a code map hub. Stop it, or pick another "
              f"port for every map with CODE_MAP_PORT=<port>.", file=sys.stderr)
        return 1
    if not foreground:
        log = registry.parent / "hub.log"
        if not _start_hub_in_background(port, idle_minutes, log):
            print(f"error: the code map hub did not start on port {port}; see {log}. "
                  "If another program holds the port, set CODE_MAP_PORT.", file=sys.stderr)
            return 1
        announce()
        return 0
    try:
        server = make_hub(
            port=port, root=root, registry=registry, profile=profile,
            pi_bin=os.environ.get("CODE_MAP_PI_BIN", "pi"), model=model, thinking=thinking, archive=archive_root(),
        )
    except OSError as exc:
        print(f"error: port {port} is taken by something that is not a code map hub ({exc}). "
              "Set CODE_MAP_PORT or pass --port.", file=sys.stderr)
        return 1
    print(f"Code map hub ({server.profile} by default, {model}, {thinking} thinking) on http://127.0.0.1:{port}/",
          flush=True)
    print(f"Ask Pi chats close after {idle_minutes} minutes with no page watching them. Stop the hub with Ctrl-C.",
          flush=True)
    if open_browser and sys.platform == "darwin":
        subprocess.run(["open", url], check=False)

    def watchdog() -> None:
        while not server._stopping:
            time.sleep(30)
            server.close_idle_chats(idle_minutes * 60)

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
