"""Tests for the local "Ask Pi" bridge that serves a code map and runs Pi in RPC mode."""

import http.client
import json
import os
import stat
import sys
import tempfile
import textwrap
import threading
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import code_map  # noqa: E402
import code_map_serve  # noqa: E402

# A stand-in for `pi --mode rpc`. It records its argv and environment, asks one
# extension dialog that the bridge must cancel, and answers each prompt.
FAKE_PI = textwrap.dedent(
    """\
    #!/usr/bin/env python3
    import json, os, sys
    log = os.environ["FAKE_PI_LOG"]
    with open(log, "a") as f:
        f.write(json.dumps({"argv": sys.argv[1:], "agent_dir": os.environ.get("PI_CODING_AGENT_DIR"),
                            "pi_env": sorted(k for k in os.environ if k.startswith("PI_")),
                            "cwd": os.getcwd()}) + "\\n")
    def out(record):
        sys.stdout.write(json.dumps(record) + "\\n"); sys.stdout.flush()
    out({"type": "extension_ui_request", "id": "ui-1", "method": "confirm", "title": "Allow?"})
    for raw in sys.stdin:
        cmd = json.loads(raw)
        with open(log, "a") as f:
            f.write(json.dumps({"stdin": cmd}) + "\\n")
        if cmd.get("type") == "prompt" and "FAIL" in cmd["message"]:
            out({"id": cmd.get("id"), "type": "response", "command": "prompt", "success": True,
                 "data": {"disposition": "started"}})
            out({"type": "agent_start"})
            out({"type": "auto_retry_start", "attempt": 1, "maxAttempts": 3, "delayMs": 1, "errorMessage": "boom"})
            out({"type": "auto_retry_end", "success": False, "attempt": 3, "finalError": "Model unreachable"})
            out({"type": "message_end", "message": {"role": "assistant", "content": [], "stopReason": "error",
                 "errorMessage": "Model unreachable"}})
            out({"type": "agent_settled", "aborted": False})
        elif cmd.get("type") == "prompt":
            out({"id": cmd.get("id"), "type": "response", "command": "prompt", "success": True,
                 "data": {"disposition": "started"}})
            out({"type": "agent_start"})
            out({"type": "message_update", "assistantMessageEvent": {"type": "text_delta", "contentIndex": 0,
                 "delta": "Hello from " + cmd["message"][:5]}})
            out({"type": "message_end", "message": {"role": "assistant",
                 "content": [{"type": "text", "text": "done"}]}})
            out({"type": "agent_settled", "aborted": False})
        elif cmd.get("type") == "abort":
            out({"id": cmd.get("id"), "type": "response", "command": "abort", "success": True})
    """
)


def _payload_html() -> str:
    payload = {"title": "Puzzle map", "summary": "How puzzles work.", "repo": "/tmp", "mode": "source",
               "head": "abc123", "nodes": [], "path": [], "files": {"a.py": {}}, "repoName": "demo"}
    data = json.dumps(payload).replace("<", "\\u003c")
    return (
        "<!doctype html><html><head><title>x</title></head><body>"
        f'<script type="application/json" id="code-map-data">{data}</script></body></html>'
    )


class InjectTests(unittest.TestCase):
    def test_page_config_carries_the_browser_zoom_for_its_address(self) -> None:
        config = code_map_serve.page_config("tok", "pi", lambda host: 2.0)
        self.assertEqual(config, {"token": "tok", "profile": "pi", "browserZoom": 2.0, "page": "", "base": ""})

    def test_bridge_config_is_injected_before_the_payload_and_cannot_close_the_script(self) -> None:
        html = code_map_serve.inject_bridge(_payload_html(), {"token": "t</script>x", "profile": "pi"})
        self.assertIn("window.__CODE_MAP_BRIDGE__", html)
        self.assertNotIn("t</script>x", html)
        self.assertLess(html.index("__CODE_MAP_BRIDGE__"), html.index('id="code-map-data"'))
        # The payload must still parse.
        self.assertEqual(code_map.extract_payload(html)["title"], "Puzzle map")


class CommandTests(unittest.TestCase):
    def test_each_profile_uses_its_own_agent_dir(self) -> None:
        home = Path("/Users/someone")
        self.assertEqual(code_map_serve.agent_dir("pi", home), home / ".pi" / "agent")
        self.assertEqual(code_map_serve.agent_dir("pi-personal", home), home / ".pi" / "pi-personal")
        with self.assertRaises(ValueError):
            code_map_serve.agent_dir("nope", home)

    def test_the_default_profile_is_the_harness_that_launched_the_server(self) -> None:
        home = Path("/Users/someone")
        self.assertEqual(code_map_serve.launching_profile({"PI_CODING_AGENT_DIR": "/Users/someone/.pi/pi-personal"}, home), "pi-personal")
        self.assertEqual(code_map_serve.launching_profile({"PI_CODING_AGENT_DIR": "/Users/someone/.pi/agent"}, home), "pi")
        self.assertEqual(code_map_serve.launching_profile({"PI_CODING_AGENT_DIR": "/Users/someone/.pi/pi-work"}, home), "pi")
        self.assertEqual(code_map_serve.launching_profile({}, home), "pi")

    def test_child_env_drops_inherited_pi_session_settings(self) -> None:
        parent = {"PATH": "/bin", "PI_CLAUDE_CLI_CONFIG_DIR": "/Users/someone/.claude-personal",
                  "PI_CODING_AGENT_SESSION_DIR": "/x", "PI_SESSION_FILE": "/y", "PI_MODEL": "m",
                  "PI_CODING_AGENT_DIR": "/Users/someone/.pi/pi-personal"}
        env = code_map_serve.child_env(parent, "pi", Path("/Users/someone"))
        self.assertEqual(env["PATH"], "/bin")
        self.assertEqual(env["PI_CODING_AGENT_DIR"], "/Users/someone/.pi/agent")
        for key in ("PI_CLAUDE_CLI_CONFIG_DIR", "PI_CODING_AGENT_SESSION_DIR", "PI_SESSION_FILE", "PI_MODEL"):
            self.assertNotIn(key, env)

    def test_chats_pin_opus_by_default_whatever_the_profile_default_is(self) -> None:
        cmd = code_map_serve.pi_command("pi", "x", Path("/tmp/ctx.md"))
        self.assertEqual(cmd[cmd.index("--model") + 1], "pi-claude-cli/claude-opus-5-5")
        self.assertEqual(cmd[cmd.index("--thinking") + 1], "medium")
        cmd = code_map_serve.pi_command("pi", "x", Path("/tmp/ctx.md"), model="other/m", thinking="high")
        self.assertEqual(cmd[cmd.index("--model") + 1], "other/m")
        self.assertEqual(cmd[cmd.index("--thinking") + 1], "high")

    def test_pi_runs_in_rpc_mode_with_read_only_tools_and_no_mcp(self) -> None:
        cmd = code_map_serve.pi_command("pi", "Ask about X", Path("/tmp/ctx.md"))
        self.assertEqual(cmd[:3], ["pi", "--mode", "rpc"])
        self.assertIn("--tools", cmd)
        self.assertEqual(cmd[cmd.index("--tools") + 1], "read,grep,find,ls")
        self.assertIn("--no-mcp", cmd)
        self.assertEqual(cmd[cmd.index("--name") + 1], "Ask about X")
        self.assertEqual(cmd[cmd.index("--append-system-prompt") + 1], "/tmp/ctx.md")

    def test_map_context_places_a_stacked_mr_in_its_stack(self) -> None:
        payload = code_map.extract_payload(_payload_html())
        payload["stack"] = {"title": "Dropbox Sign", "index": 1, "items": [
            {"iid": 1, "title": "API client", "state": "merged"},
            {"iid": 2, "title": "OAuth client", "state": "opened"},
            {"iid": 3, "title": "Provider", "state": "opened"}]}
        text = code_map_serve.map_context(payload, Path("/tmp/x.html"))
        self.assertIn("MR 2 of 3 in the stack \"Dropbox Sign\"", text)
        self.assertIn("!1 API client (merged)", text)
        self.assertIn("this one", text)

    def test_map_context_names_the_map_repo_and_commit(self) -> None:
        payload = code_map.extract_payload(_payload_html())
        text = code_map_serve.map_context(payload, Path("/tmp/map/index.html"))
        for part in ("Puzzle map", "/tmp", "abc123", "How puzzles work.", "/tmp/map/index.html", "read-only"):
            self.assertIn(part, text)


class ServerCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.log = root / "pi.log"
        fake = root / "fake-pi"
        fake.write_text(FAKE_PI)
        fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
        self.html = root / "index.html"
        self.html.write_text(_payload_html())
        os.environ["FAKE_PI_LOG"] = str(self.log)
        self.server = code_map_serve.make_server(
            self.html, profile="pi-personal", port=0, pi_bin=str(fake), token="secret-token",
            home=Path("/Users/someone"),
        )
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self) -> None:
        self.server.shutdown_all()
        self.server.server_close()
        self.tmp.cleanup()

    def request(self, method: str, path: str, body: dict | None = None, headers: dict | None = None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        data = json.dumps(body).encode() if body is not None else None
        conn.request(method, path, body=data, headers={"Content-Type": "application/json", **(headers or {})})
        resp = conn.getresponse()
        return resp.status, resp.read()

    def auth(self) -> dict:
        return {"X-Code-Map-Token": "secret-token", "Origin": f"http://127.0.0.1:{self.port}"}

    def events_until_settled(self, chat_id: str) -> list[dict]:
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        conn.request("GET", f"/api/chat/{chat_id}/events?t=secret-token")
        resp = conn.getresponse()
        self.assertEqual(resp.status, 200)
        events = []
        deadline = time.time() + 10
        while time.time() < deadline:
            line = resp.fp.readline().decode()
            if line.startswith("data: "):
                event = json.loads(line[6:])
                events.append(event)
                if event.get("type") == "agent_settled":
                    break
        conn.close()
        return events


class ServerTests(ServerCase):
    def test_page_opens_without_a_token_and_carries_the_bridge(self) -> None:
        status, body = self.request("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn(b"__CODE_MAP_BRIDGE__", body)
        self.assertIn(b"secret-token", body)

    def test_a_request_for_another_host_name_is_refused(self) -> None:
        # A rebound DNS name reaches 127.0.0.1 with its own Host header; it must never read the token.
        status, _ = self.request("GET", "/", headers={"Host": f"evil.example:{self.port}"})
        self.assertEqual(status, 403)
        status, _ = self.request("GET", "/", headers={"Host": f"localhost:{self.port}"})
        self.assertEqual(status, 200)

    def test_api_rejects_a_missing_token_or_another_origin(self) -> None:
        status, _ = self.request("POST", "/api/chat", {"title": "x"})
        self.assertEqual(status, 403)
        status, _ = self.request(
            "POST", "/api/chat", {"title": "x"},
            {"X-Code-Map-Token": "secret-token", "Origin": "http://evil.example"},
        )
        self.assertEqual(status, 403)

    def test_a_chat_runs_pi_for_the_profile_and_streams_its_reply(self) -> None:
        status, body = self.request("POST", "/api/chat", {"title": "Ask about rebuild"}, self.auth())
        self.assertEqual(status, 200, body)
        chat_id = json.loads(body)["id"]
        status, _ = self.request(
            "POST", f"/api/chat/{chat_id}/prompt",
            {"message": "Why upsert?", "images": [{"data": "aGk=", "mimeType": "image/png"}]}, self.auth(),
        )
        self.assertEqual(status, 200)
        events = self.events_until_settled(chat_id)
        deltas = [e["assistantMessageEvent"]["delta"] for e in events if e.get("type") == "message_update"]
        self.assertEqual(deltas, ["Hello from Why u"])

        records = [json.loads(line) for line in self.log.read_text().splitlines()]
        start = records[0]
        self.assertEqual(start["agent_dir"], "/Users/someone/.pi/pi-personal")
        self.assertEqual(start["cwd"], os.path.realpath("/tmp"))
        self.assertIn("rpc", start["argv"])
        stdin = [r["stdin"] for r in records if "stdin" in r]
        # The extension dialog was cancelled, and the prompt carried the image.
        self.assertIn({"type": "extension_ui_response", "id": "ui-1", "cancelled": True}, stdin)
        prompt = next(c for c in stdin if c.get("type") == "prompt")
        self.assertEqual(prompt["images"], [{"type": "image", "data": "aGk=", "mimeType": "image/png"}])
        self.assertEqual(prompt["streamingBehavior"], "followUp")

    def test_a_final_model_failure_reaches_the_page_with_its_reason(self) -> None:
        _, body = self.request("POST", "/api/chat", {"title": "x"}, self.auth())
        chat_id = json.loads(body)["id"]
        self.request("POST", f"/api/chat/{chat_id}/prompt", {"message": "FAIL please"}, self.auth())
        events = self.events_until_settled(chat_id)
        errors = [e for e in events if e.get("type") == "error"]
        self.assertTrue(errors, events)
        self.assertIn("Model unreachable", errors[0]["text"])

    def test_the_chat_process_gets_the_model_flags(self) -> None:
        _, body = self.request("POST", "/api/chat", {"title": "x"}, self.auth())
        chat_id = json.loads(body)["id"]
        self.request("POST", f"/api/chat/{chat_id}/prompt", {"message": "hi"}, self.auth())
        self.events_until_settled(chat_id)
        start = json.loads(self.log.read_text().splitlines()[0])
        self.assertIn("pi-claude-cli/claude-opus-5-5", start["argv"])
        self.assertEqual(start["pi_env"], ["PI_CODING_AGENT_DIR"])

    def test_closing_a_chat_stops_its_pi(self) -> None:
        _, body = self.request("POST", "/api/chat", {"title": "x"}, self.auth())
        chat_id = json.loads(body)["id"]
        proc = self.server.chats[chat_id].proc
        status, _ = self.request("POST", f"/api/chat/{chat_id}/close", {}, self.auth())
        self.assertEqual(status, 200)
        proc.wait(timeout=5)
        self.assertIsNotNone(proc.returncode)
        self.assertNotIn(chat_id, self.server.chats)


class RepoServerTests(unittest.TestCase):
    """The page can list, open, and search any file of the map's repository at the map's commit."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.repo = root / "repo"
        (self.repo / "pkg").mkdir(parents=True)
        (self.repo / "pkg" / "jobs.py").write_text(
            "from pkg.work import process_next_job\n\n\ndef drain():\n    return process_next_job()\n"
        )
        (self.repo / "pkg" / "work.py").write_text("def process_next_job():\n    return True\n")
        (self.repo / "web.ts").write_text("export function usePuzzles() {\n  return 1\n}\n")
        for args in (["init", "-q"], ["config", "user.email", "t@e.x"], ["config", "user.name", "T"],
                     ["add", "."], ["commit", "-q", "-m", "one"]):
            code_map._git(self.repo, *args)
        self.head = code_map._git(self.repo, "rev-parse", "HEAD").stdout.strip()
        # A later commit must not leak into the map's view of the repository.
        (self.repo / "pkg" / "work.py").write_text("def process_next_job():\n    return False\n")
        (self.repo / "late.py").write_text("x = 1\n")
        code_map._git(self.repo, "add", ".")
        code_map._git(self.repo, "commit", "-q", "-m", "two")
        payload = {"title": "t", "summary": "s", "repo": str(self.repo), "mode": "source", "head": self.head,
                   "nodes": [], "path": [], "files": {}}
        data = json.dumps(payload)
        html = root / "index.html"
        html.write_text(f'<html><body><script type="application/json" id="code-map-data">{data}</script></body></html>')
        self.server = code_map_serve.make_server(html, port=0, pi_bin="false", token="tok")
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def tearDown(self) -> None:
        self.server.shutdown_all()
        self.server.server_close()
        self.tmp.cleanup()

    def get(self, path: str, token: str = "tok"):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        conn.request("GET", path, headers={"X-Code-Map-Token": token})
        resp = conn.getresponse()
        body = resp.read()
        conn.close()
        return resp.status, (json.loads(body) if body else None)

    def test_file_list_is_the_tree_at_the_map_commit(self) -> None:
        status, body = self.get("/api/files")
        self.assertEqual(status, 200)
        self.assertEqual(sorted(body["files"]), ["pkg/jobs.py", "pkg/work.py", "web.ts"])

    def test_file_content_is_read_at_the_map_commit(self) -> None:
        status, body = self.get("/api/file?path=pkg/work.py")
        self.assertEqual(status, 200)
        self.assertEqual(body["lines"], ["def process_next_job():", "    return True"])
        self.assertEqual(body["lang"], "python")

    def test_a_path_outside_the_tree_is_refused(self) -> None:
        for bad in ("../etc/passwd", "late.py", "/etc/passwd", "pkg/../../x"):
            status, _ = self.get(f"/api/file?path={bad}")
            self.assertEqual(status, 404, bad)

    def test_definition_finds_python_and_typescript_definitions(self) -> None:
        status, body = self.get("/api/definition?name=process_next_job")
        self.assertEqual(status, 200)
        self.assertEqual(body["matches"][0]["path"], "pkg/work.py")
        self.assertEqual(body["matches"][0]["line"], 1)
        status, body = self.get("/api/definition?name=usePuzzles")
        self.assertEqual([m["path"] for m in body["matches"]], ["web.ts"])

    def test_definition_rejects_a_name_that_is_not_an_identifier(self) -> None:
        status, _ = self.get("/api/definition?name=a|b")
        self.assertEqual(status, 400)

    def test_repo_api_needs_the_token_header(self) -> None:
        status, _ = self.get("/api/files", token="wrong")
        self.assertEqual(status, 403)


class PrefsServerTests(ServerCase):
    def setUp(self) -> None:
        self.prefs_dir = tempfile.TemporaryDirectory()
        os.environ["CODE_MAP_PREFS"] = str(Path(self.prefs_dir.name) / "prefs.json")
        super().setUp()

    def tearDown(self) -> None:
        super().tearDown()
        os.environ.pop("CODE_MAP_PREFS", None)
        self.prefs_dir.cleanup()

    def test_prefs_are_saved_to_the_shared_file_and_read_back(self) -> None:
        status, _ = self.request("POST", "/api/prefs", {"theme": "nord", "codeFont": "Berkeley Mono"}, self.auth())
        self.assertEqual(status, 200)
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        conn.request("GET", "/api/prefs", headers={"X-Code-Map-Token": "secret-token"})
        prefs = json.loads(conn.getresponse().read())
        conn.close()
        self.assertEqual(prefs["theme"], "nord")
        self.assertEqual(code_map.load_prefs()["codeFont"], "Berkeley Mono")

    def test_prefs_post_needs_the_token(self) -> None:
        status, _ = self.request("POST", "/api/prefs", {"theme": "nord"})
        self.assertEqual(status, 403)


class StackServerCase(unittest.TestCase):
    """A served stack folder: one page per MR, each reading the repository at its own commit."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        repo = root / "repo"
        repo.mkdir()
        for args in (["init", "-q"], ["config", "user.email", "t@e.x"], ["config", "user.name", "T"]):
            code_map._git(repo, *args)
        (repo / "a.py").write_text("x = 1\n")
        code_map._git(repo, "add", "."); code_map._git(repo, "commit", "-q", "-m", "one")
        self.one = code_map._git(repo, "rev-parse", "HEAD").stdout.strip()
        (repo / "a.py").write_text("x = 2\n")
        code_map._git(repo, "commit", "-q", "-am", "two")
        self.two = code_map._git(repo, "rev-parse", "HEAD").stdout.strip()
        self.dir = root / "stack"
        items = []
        for name, head in (("mr-1", self.one), ("mr-2", self.two)):
            (self.dir / name).mkdir(parents=True)
            payload = {"title": name, "summary": "s", "repo": str(repo), "mode": "source", "head": head,
                       "nodes": [], "path": [], "files": {}}
            (self.dir / name / "index.html").write_text(
                f'<html><body><script type="application/json" id="code-map-data">{json.dumps(payload)}</script></body></html>'
            )
            items.append({"iid": int(name[3:]), "dir": name})
        (self.dir / "stack.json").write_text(json.dumps({"title": "Stack", "items": items}))
        self.server = code_map_serve.make_server(self.dir, port=0, pi_bin="false", token="tok")
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def tearDown(self) -> None:
        self.server.shutdown_all()
        self.server.server_close()
        self.tmp.cleanup()

    def get(self, path: str, headers: dict | None = None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        conn.request("GET", path, headers=headers or {})
        resp = conn.getresponse()
        body = resp.read()
        conn.close()
        return resp.status, resp.getheader("Location"), body


class StackServerTests(StackServerCase):
    def test_the_root_goes_to_the_first_mr(self) -> None:
        status, location, _ = self.get("/")
        self.assertEqual(status, 302)
        self.assertEqual(location, "/mr-1/")

    def test_each_mr_page_is_served_with_its_page_name(self) -> None:
        status, _, body = self.get("/mr-2/")
        self.assertEqual(status, 200)
        self.assertIn(b'"page": "mr-2"', body)
        status, _, _ = self.get("/mr-3/")
        self.assertEqual(status, 404)

    def test_file_reads_use_the_commit_of_the_page_that_asks(self) -> None:
        for page, value in (("mr-1", "x = 1"), ("mr-2", "x = 2")):
            status, _, body = self.get("/api/file?path=a.py", {"X-Code-Map-Token": "tok", "X-Code-Map-Page": page})
            self.assertEqual(status, 200)
            self.assertEqual(json.loads(body)["lines"], [value])

    def test_the_stack_status_reports_which_pages_are_ready(self) -> None:
        data = json.loads((self.dir / "stack.json").read_text())
        data["items"][1]["ready"] = False
        (self.dir / "stack.json").write_text(json.dumps(data))
        status, _, body = self.get("/api/stack", {"X-Code-Map-Token": "tok"})
        self.assertEqual(status, 200)
        items = json.loads(body)["items"]
        self.assertEqual([(i["dir"], i["ready"]) for i in items], [("mr-1", True), ("mr-2", False)])
        self.assertTrue(all("version" in i for i in items))

    def test_the_stack_status_carries_each_mr_risk(self) -> None:
        data = json.loads((self.dir / "stack.json").read_text())
        data["items"][0]["risk"] = {"level": "low", "attention": "Should review"}
        data["items"][1]["risk"] = {"pending": True}
        (self.dir / "stack.json").write_text(json.dumps(data))
        _, _, body = self.get("/api/stack", {"X-Code-Map-Token": "tok"})
        items = json.loads(body)["items"]
        self.assertEqual([i["risk"] for i in items], [{"level": "low", "attention": "Should review"}, {"pending": True}])

    def test_an_unknown_page_header_is_refused(self) -> None:
        status, _, _ = self.get("/api/files", {"X-Code-Map-Token": "tok", "X-Code-Map-Page": "mr-9"})
        self.assertEqual(status, 404)


class CliTests(unittest.TestCase):
    def test_code_map_has_a_serve_command(self) -> None:
        parser_help = code_map.build_parser().format_help()
        self.assertIn("serve", parser_help)

    def test_code_map_has_a_background_risk_command_and_serve_can_start_it(self) -> None:
        args = code_map.build_parser().parse_args(["risk-stack", "m.json", "--detach", "--jobs", "2"])
        self.assertEqual((args.manifest, args.detach, args.jobs), ("m.json", True, 2))
        self.assertTrue(code_map.build_parser().parse_args(["serve", "out", "--risk"]).risk)


class RiskJobTriggerTests(StackServerCase):
    def started(self, ready: list[bool]) -> list[list[str]]:
        data = json.loads((self.dir / "stack.json").read_text())
        for item, flag in zip(data["items"], ready):
            item["ready"] = flag
        data["manifest"] = str(self.dir / "manifest.json")
        (self.dir / "stack.json").write_text(json.dumps(data))
        calls: list[list[str]] = []
        self.server.risk_job = True
        self.server.maybe_start_risk(start=lambda argv, log: calls.append(argv) or 1)
        self.server.maybe_start_risk(start=lambda argv, log: calls.append(argv) or 1)
        return calls

    def test_the_risk_job_starts_once_when_every_page_is_ready(self) -> None:
        calls = self.started([True, True])
        self.assertEqual(calls, [["risk-stack", str(self.dir / "manifest.json")]])

    def test_the_risk_job_waits_for_pages_still_being_written(self) -> None:
        self.assertEqual(self.started([True, False]), [])


def _write_map(path: Path, title: str, repo: str = "/tmp", head: str = "abc123") -> None:
    payload = {"title": title, "summary": "s", "repo": repo, "mode": "source", "head": head,
               "nodes": [], "path": [], "files": {}}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        f'<html><body><script type="application/json" id="code-map-data">{json.dumps(payload)}</script></body></html>'
    )


def _write_stack(folder: Path, title: str) -> None:
    items = []
    for name in ("mr-1", "mr-2"):
        _write_map(folder / name / "index.html", f"{title} {name}")
        items.append({"iid": int(name[3:]), "dir": name})
    (folder / "stack.json").write_text(json.dumps({"title": title, "items": items}))


class DiscoverTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "code-maps"
        self.registry = Path(self.tmp.name) / "maps.json"

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_finds_single_maps_and_stack_folders_newest_first(self) -> None:
        _write_map(self.root / "chess" / "index.html", "How chess works")
        _write_stack(self.root / "stacks" / "adobe" / "out", "Adobe stack")
        os.utime(self.root / "chess" / "index.html", (1, 1))
        maps = code_map_serve.discover_maps(self.root, self.registry)
        self.assertEqual([(m["id"], m["kind"], m["title"]) for m in maps],
                         [("stacks-adobe", "stack", "Adobe stack"), ("chess", "map", "How chess works")])
        self.assertEqual(maps[0]["pages"], 2)

    def test_a_registered_map_outside_the_root_is_listed_with_its_profile(self) -> None:
        elsewhere = Path(self.tmp.name) / "elsewhere" / "review" / "index.html"
        _write_map(elsewhere, "Elsewhere")
        map_id = code_map_serve.register_map(elsewhere, self.registry, self.root, profile="pi-personal", risk=True)
        self.assertEqual(map_id, "review")
        [entry] = code_map_serve.discover_maps(self.root, self.registry)
        self.assertEqual((entry["id"], entry["profile"], entry["risk"]), ("review", "pi-personal", True))

    def test_a_map_under_the_root_keeps_its_folder_id_when_registered(self) -> None:
        _write_stack(self.root / "butler-stack-x" / "out", "X")
        map_id = code_map_serve.register_map(self.root / "butler-stack-x" / "out", self.registry, self.root)
        self.assertEqual(map_id, "butler-stack-x")
        self.assertEqual([m["id"] for m in code_map_serve.discover_maps(self.root, self.registry)], ["butler-stack-x"])

    def test_a_registered_map_that_was_deleted_is_dropped(self) -> None:
        gone = Path(self.tmp.name) / "gone" / "index.html"
        _write_map(gone, "Gone")
        code_map_serve.register_map(gone, self.registry, self.root)
        gone.unlink()
        self.assertEqual(code_map_serve.discover_maps(self.root, self.registry), [])


class ArchiveTests(unittest.TestCase):
    """/tmp is cleared by macOS, so the hub keeps its own copy of every map it lists."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "code-maps"
        self.registry = Path(self.tmp.name) / "maps.json"
        self.archive = Path(self.tmp.name) / "archive"

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def discover(self) -> list[dict]:
        return code_map_serve.discover_maps(self.root, self.registry, self.archive)

    def test_a_map_is_still_listed_from_its_saved_copy_after_its_folder_is_deleted(self) -> None:
        import shutil

        _write_map(self.root / "chess" / "index.html", "How chess works")
        code_map_serve.register_map(self.root / "chess" / "index.html", self.registry, self.root, profile="pi-personal")
        self.discover()
        shutil.rmtree(self.root / "chess")
        [entry] = self.discover()
        self.assertEqual((entry["id"], entry["title"], entry["archived"]), ("chess", "How chess works", True))
        self.assertEqual(entry["profile"], "pi-personal")
        self.assertTrue(Path(entry["path"]).is_relative_to(self.archive.resolve()))

    def test_a_stack_is_saved_with_every_mr_page(self) -> None:
        import shutil

        _write_stack(self.root / "stacks" / "adobe" / "out", "Adobe stack")
        self.discover()
        shutil.rmtree(self.root / "stacks")
        [entry] = self.discover()
        self.assertEqual((entry["id"], entry["kind"], entry["pages"]), ("stacks-adobe", "stack", 2))
        self.assertTrue((Path(entry["path"]) / "mr-2" / "index.html").is_file())

    def test_a_re_rendered_map_refreshes_its_saved_copy(self) -> None:
        page = self.root / "chess" / "index.html"
        _write_map(page, "First title")
        os.utime(page, (1000, 1000))
        self.discover()
        _write_map(page, "Second title")
        os.utime(page, (2000, 2000))
        self.discover()
        self.assertIn("Second title", (self.archive / "chess" / "index.html").read_text())

    def test_a_live_map_is_listed_once_with_its_original_path(self) -> None:
        _write_map(self.root / "chess" / "index.html", "How chess works")
        self.discover()
        [entry] = self.discover()
        self.assertEqual((entry["archived"], entry["path"]), (False, str((self.root / "chess" / "index.html").resolve())))


class MetadataTests(unittest.TestCase):
    """What the home page needs to group maps by feature and link each one to its MRs."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "code-maps"
        self.registry = Path(self.tmp.name) / "maps.json"

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def discover(self) -> list[dict]:
        return code_map_serve.discover_maps(self.root, self.registry)

    def test_a_stack_lists_each_mr_with_its_link_title_and_summary(self) -> None:
        folder = self.root / "stacks" / "adobe" / "out"
        _write_stack(folder, "Adobe stack")
        state = json.loads((folder / "stack.json").read_text())
        state["items"][0].update(url="https://code.example/one", title="feat: OAuth",
                                 summary="Adds the OAuth client.", state="merged")
        (folder / "stack.json").write_text(json.dumps(state))
        [entry] = self.discover()
        first = entry["items"][0]
        self.assertEqual((first["iid"], first["url"], first["title"], first["summary"], first["state"]),
                         (1, "https://code.example/one", "feat: OAuth", "Adds the OAuth client.", "merged"))
        self.assertEqual(entry["group"], "Adobe stack")

    def test_a_map_carries_its_summary_and_the_repository_behind_its_worktree(self) -> None:
        _write_map(self.root / "review" / "index.html", "Intake defaults", repo="/tmp/worktrees/butler/review-1")
        [entry] = self.discover()
        self.assertEqual((entry["summary"], entry["repo"], entry["group"]), ("s", "butler", "butler"))

    def test_feature_and_links_given_to_serve_group_and_link_the_map(self) -> None:
        page = self.root / "review" / "index.html"
        _write_map(page, "Intake defaults")
        code_map_serve.register_map(page, self.registry, self.root, feature="Intake setup",
                                    links=["https://github.example/o/r/pull/7"])
        [entry] = self.discover()
        self.assertEqual(entry["group"], "Intake setup")
        self.assertEqual(entry["links"], [{"label": "PR 7", "url": "https://github.example/o/r/pull/7"}])

    def test_registering_again_without_a_feature_keeps_the_one_already_set(self) -> None:
        page = self.root / "review" / "index.html"
        _write_map(page, "Intake defaults")
        code_map_serve.register_map(page, self.registry, self.root, feature="Intake setup")
        code_map_serve.register_map(page, self.registry, self.root)
        self.assertEqual(self.discover()[0]["group"], "Intake setup")

    def test_set_map_meta_moves_a_map_to_another_group_and_clears_it(self) -> None:
        _write_map(self.root / "chess" / "index.html", "How chess works")
        code_map_serve.set_map_meta(self.registry, "chess", feature="Puzzles")
        self.assertEqual(self.discover()[0]["group"], "Puzzles")
        code_map_serve.set_map_meta(self.registry, "chess", feature="")
        self.assertEqual(self.discover()[0]["group"], "tmp")


class HubTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "code-maps"
        self.registry = Path(self.tmp.name) / "maps.json"
        repo = Path(self.tmp.name) / "repo"
        repo.mkdir()
        for args in (["init", "-q"], ["config", "user.email", "t@e.x"], ["config", "user.name", "T"]):
            code_map._git(repo, *args)
        (repo / "a.py").write_text("x = 1\n")
        code_map._git(repo, "add", "."); code_map._git(repo, "commit", "-q", "-m", "one")
        head = code_map._git(repo, "rev-parse", "HEAD").stdout.strip()
        _write_map(self.root / "chess" / "index.html", "How chess works", repo=str(repo), head=head)
        _write_stack(self.root / "stacks" / "adobe" / "out", "Adobe stack")
        self.server = code_map_serve.make_hub(
            port=0, root=self.root, registry=self.registry, pi_bin="false", token="tok", profile="pi",
        )
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def tearDown(self) -> None:
        self.server.shutdown_all()
        self.server.server_close()
        self.tmp.cleanup()

    def get(self, path: str, headers: dict | None = None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        conn.request("GET", path, headers=headers or {})
        resp = conn.getresponse()
        body = resp.read()
        conn.close()
        return resp.status, resp.getheader("Location"), body

    def test_the_home_page_lists_every_map_with_a_stable_link(self) -> None:
        status, _, body = self.get("/")
        self.assertEqual(status, 200)
        for part in (b"How chess works", b'href="/m/chess/"', b"Adobe stack", b'href="/m/stacks-adobe/"'):
            self.assertIn(part, body)

    def test_the_map_list_is_also_json_and_says_it_is_a_hub(self) -> None:
        status, _, body = self.get("/api/hub")
        self.assertEqual((status, json.loads(body)["hub"]), (200, True))
        status, _, body = self.get("/api/maps")
        self.assertEqual([m["id"] for m in json.loads(body)["maps"]][:2].count("chess"), 1)

    def test_a_map_opens_at_its_own_path_with_its_base_in_the_bridge(self) -> None:
        status, _, body = self.get("/m/chess/")
        self.assertEqual(status, 200)
        self.assertIn(b'"base": "/m/chess"', body)
        self.assertEqual(self.get("/m/nope/")[0], 404)

    def test_a_stack_opens_on_its_first_mr_under_its_path(self) -> None:
        status, location, _ = self.get("/m/stacks-adobe/")
        self.assertEqual((status, location), (302, "/m/stacks-adobe/mr-1/"))
        status, _, body = self.get("/m/stacks-adobe/mr-2/")
        self.assertEqual(status, 200)
        self.assertIn(b'"page": "mr-2"', body)

    def test_the_api_works_under_the_map_path(self) -> None:
        status, _, body = self.get("/m/chess/api/file?path=a.py", {"X-Code-Map-Token": "tok"})
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["lines"], ["x = 1"])
        self.assertEqual(self.get("/m/chess/api/file?path=a.py")[0], 403)

    def test_a_page_rendered_before_the_hub_reaches_its_map_through_the_referer(self) -> None:
        # Maps rendered earlier carry page code that calls /api/... and /mr-N/ at the root.
        ref = f"http://127.0.0.1:{self.port}/m/chess/"
        status, _, body = self.get("/api/file?path=a.py", {"X-Code-Map-Token": "tok", "Referer": ref})
        self.assertEqual((status, json.loads(body)["lines"]), (200, ["x = 1"]))
        ref = f"http://127.0.0.1:{self.port}/m/stacks-adobe/mr-1/"
        status, location, _ = self.get("/mr-2/?t=tok", {"Referer": ref})
        self.assertEqual((status, location), (302, "/m/stacks-adobe/mr-2/"))
        self.assertEqual(self.get("/api/file?path=a.py", {"X-Code-Map-Token": "tok"})[0], 404)

    def test_a_map_rendered_after_the_hub_started_shows_up(self) -> None:
        _write_map(self.root / "later" / "index.html", "Rendered later")
        self.assertIn(b"Rendered later", self.get("/")[2])
        self.assertEqual(self.get("/m/later/")[0], 200)

    def test_another_host_name_cannot_read_the_hub(self) -> None:
        self.assertEqual(self.get("/", {"Host": f"evil.example:{self.port}"})[0], 403)

    def test_hub_alive_tells_a_running_hub_from_a_free_port(self) -> None:
        self.assertTrue(code_map_serve.hub_alive(self.port))
        import socket
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            free = s.getsockname()[1]
        self.assertFalse(code_map_serve.hub_alive(free))

    def post(self, path: str, body: dict, headers: dict | None = None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        conn.request("POST", path, body=json.dumps(body), headers={"Content-Type": "application/json", **(headers or {})})
        resp = conn.getresponse()
        data = resp.read()
        conn.close()
        return resp.status, data

    def test_the_home_page_groups_maps_and_shows_their_summary(self) -> None:
        code_map_serve.set_map_meta(self.registry, "chess", feature="Chess puzzles")
        body = self.get("/")[2].decode()
        self.assertIn('data-group="Chess puzzles"', body)
        self.assertIn('data-group="Adobe stack"', body)
        self.assertIn('href="/m/stacks-adobe/mr-2/"', body)

    def test_the_home_page_moves_a_map_to_another_group(self) -> None:
        origin = {"Origin": f"http://127.0.0.1:{self.port}"}
        status, _ = self.post("/api/hub/meta", {"ids": ["chess"], "feature": "Chess"}, origin)
        self.assertEqual(status, 403)
        status, _ = self.post("/api/hub/meta", {"ids": ["chess"], "feature": "Chess"},
                              {**origin, "X-Code-Map-Token": "tok"})
        self.assertEqual(status, 200)
        maps = json.loads(self.get("/api/maps")[2])["maps"]
        self.assertEqual(next(m for m in maps if m["id"] == "chess")["group"], "Chess")

    def test_a_chat_uses_the_profile_its_map_was_registered_with(self) -> None:
        code_map_serve.register_map(self.root / "chess" / "index.html", self.registry, self.root, profile="pi-personal")
        self.assertEqual(self.server.site("chess").profile, "pi-personal")
        self.assertEqual(self.server.site("stacks-adobe").profile, "pi")


class IdleChatTests(ServerCase):
    def test_idle_chats_close_but_the_server_keeps_running(self) -> None:
        status, body = self.request("POST", "/api/chat", {"title": "q"}, self.auth())
        chat_id = json.loads(body)["id"]
        chat = self.server.chats[chat_id]
        self.assertEqual(self.server.close_idle_chats(idle_seconds=60, now=chat.last_seen + 30), [])
        self.assertEqual(self.server.close_idle_chats(idle_seconds=60, now=chat.last_seen + 61), [chat_id])
        self.assertNotIn(chat_id, self.server.chats)
        self.assertEqual(self.request("GET", "/")[0], 200)


class FreshThemeTests(unittest.TestCase):
    def test_a_served_page_gets_the_current_themes_not_the_ones_baked_in_at_render_time(self) -> None:
        old = [{"slug": "4coder", "name": "4coder", "colors": {"purple": "#A970FF"}}]
        payload = {"title": "t", "themes": old, "defaultTheme": "4coder", "note": "</script> & <b>"}
        data = json.dumps(payload).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
        html = f'<html><body><script type="application/json" id="code-map-data">{data}</script></body></html>'
        fresh = [{"slug": "4coder", "name": "4coder", "colors": {"purple": "#B8913A"}}]
        out = code_map_serve.current_page(html, lambda: fresh)
        result = code_map.extract_payload(out)
        self.assertEqual(result["themes"], fresh)
        self.assertEqual(result["note"], "</script> & <b>")
        self.assertNotIn("</script> &", out)

    def test_a_served_page_gets_the_current_page_code_too(self) -> None:
        payload = {"title": "Old map", "themes": [], "note": "</script> & <b>"}
        data = json.dumps(payload).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
        html = f'<html><body>old page code<script type="application/json" id="code-map-data">{data}</script></body></html>'
        out = code_map_serve.current_page(html)
        self.assertNotIn("old page code", out)
        self.assertIn("__CODE_MAP_BRIDGE__", code_map_serve.inject_bridge(out, {}))
        result = code_map.extract_payload(out)
        self.assertEqual((result["title"], result["note"]), ("Old map", "</script> & <b>"))
        self.assertTrue(result["themes"])

    def test_no_themes_found_keeps_the_baked_in_ones(self) -> None:
        html = '<html><body><script type="application/json" id="code-map-data">{"themes": [1]}</script></body></html>'
        self.assertEqual(code_map.extract_payload(code_map_serve.current_page(html, lambda: []))["themes"], [1])


class HubPortTests(unittest.TestCase):
    def test_the_hub_port_is_fixed_unless_the_environment_overrides_it(self) -> None:
        self.assertEqual(code_map_serve.hub_port({}), 7770)
        self.assertEqual(code_map_serve.hub_port({"CODE_MAP_PORT": "8123"}), 8123)

    def test_serve_takes_an_optional_target(self) -> None:
        self.assertIsNone(code_map.build_parser().parse_args(["serve"]).html)

    def test_serve_takes_a_feature_and_mr_links(self) -> None:
        args = code_map.build_parser().parse_args(
            ["serve", "x.html", "--feature", "Intake", "--link", "https://a", "--link", "https://b"])
        self.assertEqual((args.feature, args.link), ("Intake", ["https://a", "https://b"]))

    def test_port_holder_names_what_holds_a_busy_port(self) -> None:
        import socket

        with socket.socket() as busy:
            busy.bind(("127.0.0.1", 0))
            busy.listen()
            port = busy.getsockname()[1]
            self.assertIsNotNone(code_map_serve.port_holder(port))
        self.assertIsNone(code_map_serve.port_holder(port))

    def test_the_login_agent_runs_the_hub_in_the_foreground_on_its_port(self) -> None:
        plist = code_map_serve.hub_plist(Path("/x/code_map.py"), "/usr/bin/python3", 7770, "/bin", Path("/l.log"))
        self.assertEqual(plist["ProgramArguments"],
                         ["/usr/bin/python3", "/x/code_map.py", "serve", "--foreground", "--no-open", "--port", "7770"])
        self.assertTrue(plist["RunAtLoad"])
        # A hub that already answers makes serve exit 0; launchd restarts only a hub that failed.
        self.assertEqual(plist["KeepAlive"], {"SuccessfulExit": False})
        self.assertEqual(plist["EnvironmentVariables"]["PATH"], "/bin")

    def test_the_login_agent_refuses_code_from_a_temporary_worktree(self) -> None:
        with self.assertRaises(ValueError):
            code_map_serve.hub_install(Path("/private/tmp/worktrees/dotfiles/x/code_map.py"), 7770)

    def test_code_map_has_a_hub_command(self) -> None:
        self.assertEqual(code_map.build_parser().parse_args(["hub", "status"]).action, "status")

    def test_the_archive_lives_outside_tmp_unless_overridden(self) -> None:
        self.assertEqual(code_map_serve.archive_root({}), Path.home() / ".local" / "share" / "code-maps")
        self.assertEqual(code_map_serve.archive_root({"CODE_MAP_ARCHIVE": "/x"}), Path("/x"))


if __name__ == "__main__":
    unittest.main()
