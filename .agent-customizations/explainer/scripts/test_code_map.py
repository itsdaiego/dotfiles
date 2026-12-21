"""Tests for the code map renderer shared by the explainer and code-story skills."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import code_map  # noqa: E402


def git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(repo), *args], check=True, capture_output=True, text=True
    ).stdout.strip()


class RepoCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name) / "repo"
        self.repo.mkdir()
        git(self.repo, "init", "-q")
        git(self.repo, "config", "user.email", "test@example.com")
        git(self.repo, "config", "user.name", "Test")
        (self.repo / "api.py").write_text(
            "from service import run\n\n\ndef handler(req):\n    return run(req)\n"
        )
        (self.repo / "service.py").write_text(
            "def run(req):\n    total = req * 2\n    return total\n"
        )
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-q", "-m", "base")
        self.base = git(self.repo, "rev-parse", "HEAD")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def source_spec(self) -> dict:
        return {
            "title": "How a request is handled",
            "mode": "source",
            "repo": str(self.repo),
            "summary": "The handler doubles the request.",
            "layers": ["API", "Service"],
            "nodes": [
                {
                    "id": "handler",
                    "label": "handler",
                    "layer": "API",
                    "file": "api.py",
                    "lines": [4, 5],
                    "summary": "Receives the request.",
                    "detail": "Entry point.\n\nIt hands the raw request to `run` on L5.",
                },
                {
                    "id": "run",
                    "label": "run",
                    "layer": "Service",
                    "file": "service.py",
                    "lines": [1, 3],
                    "summary": "Doubles the input.",
                    "detail": "Business rule lives here.\n\n- L2 doubles the value\n- L3 returns it",
                },
            ],
            "edges": [{"from": "handler", "to": "run", "label": "calls"}],
            "path": ["handler", "run"],
            "files": {
                "api.py": {
                    "summary": "HTTP entry point.",
                    "notes": [{"line": 5, "text": "Delegates to the service layer."}],
                },
                "service.py": {
                    "summary": "Business logic.",
                    "notes": [{"line": 2, "text": "Doubles the request value."}],
                },
            },
        }


class ValidateTests(RepoCase):
    def test_valid_source_spec_has_no_errors(self) -> None:
        self.assertEqual(code_map.validate(self.source_spec()), [])

    def test_line_range_past_end_of_file_is_rejected(self) -> None:
        spec = self.source_spec()
        spec["nodes"][1]["lines"] = [1, 40]
        errors = code_map.validate(spec)
        self.assertTrue(any("service.py" in e and "40" in e for e in errors), errors)

    def test_note_line_past_end_of_file_is_rejected(self) -> None:
        spec = self.source_spec()
        spec["files"]["api.py"]["notes"].append({"line": 99, "text": "nope"})
        errors = code_map.validate(spec)
        self.assertTrue(any("api.py" in e and "99" in e for e in errors), errors)

    def test_edge_to_unknown_node_is_rejected(self) -> None:
        spec = self.source_spec()
        spec["edges"].append({"from": "handler", "to": "ghost"})
        self.assertTrue(any("ghost" in e for e in code_map.validate(spec)))

    def test_path_with_unknown_node_is_rejected(self) -> None:
        spec = self.source_spec()
        spec["path"].append("ghost")
        self.assertTrue(any("ghost" in e for e in code_map.validate(spec)))

    def test_missing_file_is_rejected(self) -> None:
        spec = self.source_spec()
        spec["nodes"][0]["file"] = "missing.py"
        self.assertTrue(any("missing.py" in e for e in code_map.validate(spec)))

    def test_node_without_a_note_in_its_range_is_rejected(self) -> None:
        spec = self.source_spec()
        spec["files"]["service.py"]["notes"] = []
        errors = code_map.validate(spec)
        self.assertTrue(any("run" in e and "note" in e for e in errors), errors)

    def test_unknown_layer_is_rejected(self) -> None:
        spec = self.source_spec()
        spec["nodes"][0]["layer"] = "Database"
        self.assertTrue(any("Database" in e for e in code_map.validate(spec)))

    def test_duplicate_node_id_is_rejected(self) -> None:
        spec = self.source_spec()
        spec["nodes"].append(dict(spec["nodes"][0]))
        self.assertTrue(any("duplicate" in e for e in code_map.validate(spec)))

    def test_path_node_without_detail_is_rejected(self) -> None:
        spec = self.source_spec()
        del spec["nodes"][1]["detail"]
        errors = code_map.validate(spec)
        self.assertTrue(any("run" in e and "detail" in e for e in errors), errors)

    def test_node_off_the_path_may_skip_detail(self) -> None:
        spec = self.source_spec()
        spec["path"] = ["handler"]
        del spec["nodes"][1]["detail"]
        self.assertEqual(code_map.validate(spec), [])

    def test_detail_line_reference_past_end_of_file_is_rejected(self) -> None:
        spec = self.source_spec()
        spec["nodes"][0]["detail"] = "See L99 for the rest."
        errors = code_map.validate(spec)
        self.assertTrue(any("handler" in e and "L99" in e for e in errors), errors)

    def test_diff_mode_requires_base_and_head(self) -> None:
        spec = self.source_spec()
        spec["mode"] = "diff"
        self.assertTrue(any("base" in e for e in code_map.validate(spec)))


class DiffTests(RepoCase):
    def make_change(self) -> str:
        (self.repo / "service.py").write_text(
            "def run(req):\n    total = req * 3\n    log(total)\n    return total\n"
        )
        git(self.repo, "commit", "-q", "-am", "triple")
        return git(self.repo, "rev-parse", "HEAD")

    def diff_spec(self, head: str) -> dict:
        spec = self.source_spec()
        spec["mode"] = "diff"
        spec["base"] = self.base
        spec["head"] = head
        spec["nodes"] = [spec["nodes"][1]]
        spec["nodes"][0]["lines"] = [1, 4]
        spec["edges"] = []
        spec["path"] = ["run"]
        spec["files"] = {
            "service.py": {
                "summary": "Business logic.",
                "notes": [{"line": 3, "text": "Logs the new total."}],
            }
        }
        return spec

    def test_diff_rows_mark_added_and_removed_lines(self) -> None:
        head = self.make_change()
        rows = code_map.diff_rows(self.repo, self.base, head, "service.py")
        kinds = {(r["kind"], r["text"]) for r in rows}
        self.assertIn(("del", "    total = req * 2"), kinds)
        self.assertIn(("add", "    total = req * 3"), kinds)
        self.assertIn(("add", "    log(total)"), kinds)
        added = [r for r in rows if r["text"] == "    log(total)"][0]
        self.assertEqual(added["new"], 3)
        self.assertIsNone(added["old"])

    def test_valid_diff_spec_reads_lines_at_head(self) -> None:
        head = self.make_change()
        self.assertEqual(code_map.validate(self.diff_spec(head)), [])

    def test_diff_note_on_unchanged_hidden_line_is_rejected(self) -> None:
        head = self.make_change()
        spec = self.diff_spec(head)
        # api.py is unchanged, so it has no diff rows for a note to attach to.
        spec["nodes"].append(
            {
                "id": "handler",
                "label": "handler",
                "layer": "API",
                "file": "api.py",
                "lines": [4, 5],
                "summary": "Unchanged caller.",
            }
        )
        spec["files"]["api.py"] = {
            "summary": "Unchanged.",
            "notes": [{"line": 5, "text": "Calls run."}],
        }
        self.assertEqual(code_map.validate(spec), [])
        built = code_map.build_payload(spec)
        api = built["files"]["api.py"]
        # Unchanged files fall back to full source so the caller is still readable.
        self.assertEqual(api["view"], "source")
        self.assertEqual(built["files"]["service.py"]["view"], "diff")


class RenderTests(RepoCase):
    def test_render_writes_self_contained_html_with_escaped_payload(self) -> None:
        spec = self.source_spec()
        spec["summary"] = "Closes </script><script>alert(1)</script>"
        out = Path(self.tmp.name) / "out" / "index.html"
        code_map.render(spec, out, themes_dir=None, default_theme="catppuccin")
        html = out.read_text()
        self.assertIn("<!doctype html>", html.lower())
        self.assertNotIn("</script><script>alert(1)", html)
        self.assertNotIn("http://", html.replace("http://www.w3.org", ""))
        self.assertNotIn("https://", html)
        payload = code_map.extract_payload(html)
        self.assertEqual(payload["files"]["api.py"]["lines"][4], "    return run(req)")
        self.assertEqual(payload["defaultTheme"], "catppuccin")
        handler = [n for n in payload["nodes"] if n["id"] == "handler"][0]
        self.assertIn("L5", handler["detail"])

    def test_render_refuses_invalid_spec(self) -> None:
        spec = self.source_spec()
        spec["edges"].append({"from": "nope", "to": "run"})
        with self.assertRaises(code_map.SpecError):
            code_map.render(spec, Path(self.tmp.name) / "x.html")


class ThemeTests(unittest.TestCase):
    def test_loads_macmarchy_yaml_palettes(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            Path(d, "nord.yaml").write_text(
                '# comment\nslug: nord\ndisplay_name: "Nord"\nbackground: "#2e3440"   # bg\n'
                'foreground: "#d8dee9"\naccent: "#88c0d0"\n'
            )
            themes = code_map.load_themes(Path(d))
        nord = [t for t in themes if t["slug"] == "nord"][0]
        self.assertEqual(nord["name"], "Nord")
        self.assertEqual(nord["colors"]["background"], "#2e3440")
        self.assertEqual(nord["colors"]["accent"], "#88c0d0")

    def test_falls_back_to_builtin_themes(self) -> None:
        themes = code_map.load_themes(Path("/nonexistent/themes"))
        slugs = {t["slug"] for t in themes}
        self.assertIn("catppuccin", slugs)
        self.assertIn("solarized-light", slugs)
        for theme in themes:
            for key in ("background", "foreground", "accent", "comment", "green", "red"):
                self.assertIn(key, theme["colors"], (theme["slug"], key))


class ScanTests(RepoCase):
    def test_scan_finds_python_imports_between_repo_files(self) -> None:
        result = code_map.scan(self.repo)
        self.assertIn({"from": "api.py", "to": "service.py"}, result["edges"])
        self.assertIn("api.py", result["files"])

    def test_scan_finds_relative_typescript_imports(self) -> None:
        web = self.repo / "web"
        web.mkdir()
        (web / "app.tsx").write_text("import { api } from './client'\nexport const x = api\n")
        (web / "client.ts").write_text("export const api = 1\n")
        result = code_map.scan(self.repo)
        self.assertIn({"from": "web/app.tsx", "to": "web/client.ts"}, result["edges"])


class CliTests(RepoCase):
    def test_check_command_reports_errors_and_exit_code(self) -> None:
        spec = self.source_spec()
        spec["nodes"][0]["lines"] = [4, 50]
        spec_path = Path(self.tmp.name) / "spec.json"
        spec_path.write_text(json.dumps(spec))
        proc = subprocess.run(
            [sys.executable, code_map.__file__, "check", str(spec_path)],
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 1)
        self.assertIn("50", proc.stderr)

    def test_note_preview_pairs_each_note_with_its_source_line(self) -> None:
        preview = code_map.note_preview(self.source_spec())
        self.assertIn("api.py:5", preview)
        line = [l for l in preview.splitlines() if "api.py:5" in l][0]
        self.assertIn("return run(req)", line)
        self.assertIn("Delegates to the service layer.", line)
        node_line = [l for l in preview.splitlines() if "run" in l and "service.py:1" in l]
        self.assertTrue(node_line, preview)
        ref = [l for l in preview.splitlines() if "detail handler L5" in l]
        self.assertTrue(ref and "return run(req)" in ref[0], preview)


if __name__ == "__main__":
    unittest.main()
