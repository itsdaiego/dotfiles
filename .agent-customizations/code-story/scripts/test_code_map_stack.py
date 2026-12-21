"""Tests for finding stacked MRs and rendering a stack of code maps."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import code_map  # noqa: E402
import code_map_stack as stack  # noqa: E402

PROJECT = "group/app"


def mr(iid, source, target, state="opened", head=None, base=None, pipeline="success", title=None):
    return {
        "iid": iid, "title": title or f"MR {iid}", "web_url": f"https://gitlab.example/{PROJECT}/-/merge_requests/{iid}",
        "state": state, "draft": False, "source_branch": source, "target_branch": target,
        "sha": head or f"h{iid}", "diff_refs": {"base_sha": base or f"b{iid}", "head_sha": head or f"h{iid}"},
        "head_pipeline": {"status": pipeline} if pipeline else None,
    }


class FakeGitLab:
    """Answers the GitLab API paths the stack finder uses, and records each call."""

    def __init__(self, mrs, default_branch="main", discussions=None):
        self.mrs = {m["iid"]: m for m in mrs}
        self.default_branch = default_branch
        self.discussions = discussions or {}
        self.calls = []

    def __call__(self, path, paginate=False):
        self.calls.append((path, paginate))
        base = f"projects/{stack.quote_project(PROJECT)}"
        if path == base:
            return {"default_branch": self.default_branch}
        if path.startswith(base + "/merge_requests?"):
            query = dict(part.split("=", 1) for part in path.split("?", 1)[1].split("&"))
            rows = list(self.mrs.values())
            for key in ("source_branch", "target_branch"):
                if key in query:
                    rows = [m for m in rows if m[key] == query[key]]
            if query.get("state", "all") != "all":
                rows = [m for m in rows if m["state"] == query["state"]]
            if "search" in query:
                rows = [m for m in rows if query["search"].lower() in m["title"].lower()]
            return [{k: v for k, v in m.items() if k != "diff_refs"} for m in rows]
        if path.endswith("/discussions?per_page=100"):
            iid = int(path.split("/merge_requests/")[1].split("/")[0])
            return self.discussions.get(iid, [])
        if "/merge_requests/" in path:
            return self.mrs[int(path.rsplit("/", 1)[1])]
        raise AssertionError(f"unexpected path {path}")


def thread(resolved):
    return {"notes": [{"resolvable": True, "resolved": resolved}]}


class ParseTests(unittest.TestCase):
    def test_concatenated_pages_from_glab_paginate_are_joined(self) -> None:
        text = '[{"iid": 1}, {"iid": 2}]\n[{"iid": 3}]\n'
        self.assertEqual([m["iid"] for m in stack.parse_pages(text)], [1, 2, 3])

    def test_a_single_object_parses_as_itself(self) -> None:
        self.assertEqual(stack.parse_pages('{"iid": 7}'), {"iid": 7})


class FindStackTests(unittest.TestCase):
    def setUp(self) -> None:
        # main <- a (1) <- b (2) <- c (3) <- d (4); 1 is merged, 3 has one open thread.
        self.gitlab = FakeGitLab(
            [
                mr(1, "a", "main", state="merged"), mr(2, "b", "a"), mr(3, "c", "b", pipeline="failed"),
                mr(4, "d", "c"), mr(9, "x", "main"), mr(10, "b-old", "a", state="closed"),
            ],
            discussions={3: [thread(False), thread(True)]},
        )

    def test_any_mr_in_the_middle_finds_the_whole_chain_in_order(self) -> None:
        found = stack.find_stack(PROJECT, 3, self.gitlab)
        self.assertEqual([item["iid"] for item in found["items"]], [1, 2, 3, 4])
        self.assertEqual([item["parent"] for item in found["items"]], [None, 1, 2, 3])
        self.assertEqual(found["items"][0]["state"], "merged")

    def test_each_item_carries_its_own_base_head_ci_and_open_threads(self) -> None:
        found = stack.find_stack(PROJECT, 2, self.gitlab)
        third = found["items"][2]
        self.assertEqual((third["base"], third["head"]), ("b3", "h3"))
        self.assertEqual(third["pipeline"], "failed")
        self.assertEqual(third["open_threads"], 1)
        self.assertEqual(third["source_branch"], "c")

    def test_branch_queries_are_paginated(self) -> None:
        stack.find_stack(PROJECT, 2, self.gitlab)
        branch_calls = [c for c in self.gitlab.calls if "merge_requests?" in c[0]]
        self.assertTrue(branch_calls)
        self.assertTrue(all(paginate for _, paginate in branch_calls))
        self.assertTrue(all("per_page=100" in path for path, _ in branch_calls))

    def test_closed_mrs_are_not_part_of_the_stack(self) -> None:
        found = stack.find_stack(PROJECT, 1, self.gitlab)
        self.assertNotIn(10, [item["iid"] for item in found["items"]])

    def test_a_fork_keeps_every_branch_and_says_so(self) -> None:
        self.gitlab.mrs[5] = mr(5, "e", "c")
        found = stack.find_stack(PROJECT, 2, self.gitlab)
        self.assertEqual([item["iid"] for item in found["items"]], [1, 2, 3, 4, 5])
        self.assertEqual(found["items"][3]["parent"], 3)
        self.assertEqual(found["items"][4]["parent"], 3)
        self.assertTrue(found["forks"])

    def test_an_explicit_list_keeps_the_given_order(self) -> None:
        found = stack.stack_from_list(PROJECT, [4, 2, 9], self.gitlab)
        self.assertEqual([item["iid"] for item in found["items"]], [4, 2, 9])


class DossierTests(unittest.TestCase):
    def test_dossier_holds_the_stat_the_diff_and_numbered_changed_files(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            repo = Path(d)
            git = lambda *a: subprocess.run(["git", "-C", d, *a], check=True, capture_output=True, text=True).stdout.strip()  # noqa: E731
            git("init", "-q"); git("config", "user.email", "t@e.x"); git("config", "user.name", "T")
            (repo / "a.py").write_text("x = 1\n"); git("add", "."); git("commit", "-q", "-m", "base")
            base = git("rev-parse", "HEAD")
            (repo / "a.py").write_text("x = 2\ny = 3\n")
            (repo / "tests").mkdir(); (repo / "tests" / "test_a.py").write_text("def test():\n    assert True\n")
            git("add", "."); git("commit", "-q", "-m", "head")
            head = git("rev-parse", "HEAD")
            text = stack.dossier(repo, base, head)
        self.assertIn("2 files changed", text)
        self.assertIn("+y = 3", text)
        self.assertIn("## a.py at head (numbered)", text)
        self.assertIn("     2\ty = 3", text)
        self.assertIn("## tests/test_a.py at head (numbered)", text)


class DossierSizeTests(unittest.TestCase):
    def test_a_long_file_shows_numbered_windows_around_its_changes_and_the_total_stays_bounded(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            repo = Path(d)
            git = lambda *a: subprocess.run(["git", "-C", d, *a], check=True, capture_output=True, text=True).stdout.strip()  # noqa: E731
            git("init", "-q"); git("config", "user.email", "t@e.x"); git("config", "user.name", "T")
            lines = [f"value_{i} = {i}" for i in range(1, 2001)]
            (repo / "big.py").write_text("\n".join(lines) + "\n"); git("add", "."); git("commit", "-q", "-m", "base")
            base = git("rev-parse", "HEAD")
            lines[999] = "value_1000 = 'changed'"
            (repo / "big.py").write_text("\n".join(lines) + "\n"); git("commit", "-q", "-am", "head")
            head = git("rev-parse", "HEAD")
            text = stack.dossier(repo, base, head)
        self.assertIn("## big.py at head (numbered windows around the changes)", text)
        self.assertIn("  1000\tvalue_1000 = 'changed'", text)
        self.assertIn("   970\t", text)
        self.assertNotIn("     5\tvalue_5 = 5", text)
        self.assertLess(len(text), 20_000)


class ListTests(unittest.TestCase):
    def test_listing_filters_and_paginates(self) -> None:
        gitlab = FakeGitLab([mr(1, "a", "main", title="Dropbox Sign API client"), mr(2, "b", "a", title="Adobe region")])
        rows = stack.list_mrs(PROJECT, gitlab, search="dropbox", state="opened")
        self.assertEqual([row["iid"] for row in rows], [1])
        path, paginate = gitlab.calls[-1]
        self.assertTrue(paginate)
        self.assertIn("search=dropbox", path)
        self.assertIn("per_page=100", path)


class RenderStackTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.repo = root / "repo"
        self.repo.mkdir()
        git = lambda *a: subprocess.run(["git", "-C", str(self.repo), *a], check=True, capture_output=True, text=True).stdout.strip()  # noqa: E731
        git("init", "-q"); git("config", "user.email", "t@e.x"); git("config", "user.name", "T")
        (self.repo / "a.py").write_text("def a():\n    return 1\n")
        git("add", "."); git("commit", "-q", "-m", "base")
        self.base = git("rev-parse", "HEAD")
        (self.repo / "a.py").write_text("def a():\n    return 2\n")
        git("commit", "-q", "-am", "one")
        self.one = git("rev-parse", "HEAD")
        (self.repo / "b.py").write_text("def b():\n    return a()\n")
        git("add", "."); git("commit", "-q", "-m", "two")
        self.two = git("rev-parse", "HEAD")
        self.work = root / "work"
        self.work.mkdir()

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def spec(self, base, head, path, label):
        return {
            "title": label, "mode": "diff", "repo": str(self.repo), "base": base, "head": head,
            "summary": f"{label} summary.",
            "nodes": [{"id": "n", "label": label, "file": path, "lines": [1, 2], "summary": "s", "detail": "d"}],
            "path": ["n"], "files": {path: {"summary": "f", "notes": [{"line": 2, "text": "note"}]}},
        }

    def manifest(self):
        for name, spec in (("one", self.spec(self.base, self.one, "a.py", "One")),
                           ("two", self.spec(self.one, self.two, "b.py", "Two"))):
            (self.work / f"{name}.json").write_text(json.dumps(spec))
        manifest = {
            "title": "Demo stack", "project": PROJECT,
            "items": [
                {"iid": 11, "title": "One", "summary": "First step.", "state": "merged", "base": self.base,
                 "head": self.one, "pipeline": "success", "open_threads": 0, "url": "https://x/11", "spec": "one.json"},
                {"iid": 12, "title": "Two", "summary": "Second step.", "state": "opened", "base": self.one,
                 "head": self.two, "pipeline": "failed", "open_threads": 2, "url": "https://x/12", "spec": "two.json"},
            ],
        }
        path = self.work / "stack.json"
        path.write_text(json.dumps(manifest))
        return path

    def test_each_mr_gets_its_own_page_with_the_stack_bar_data(self) -> None:
        out = self.work / "out"
        stack.render_stack(self.manifest(), out, themes_dir=None, fonts={"ui": [], "code": []}, browser_zoom=1.0)
        first = code_map.extract_payload((out / "mr-11" / "index.html").read_text())
        second = code_map.extract_payload((out / "mr-12" / "index.html").read_text())
        self.assertEqual(first["stack"]["index"], 0)
        self.assertEqual(second["stack"]["index"], 1)
        self.assertEqual([i["dir"] for i in second["stack"]["items"]], ["mr-11", "mr-12"])
        self.assertEqual(second["stack"]["items"][1]["open_threads"], 2)
        self.assertEqual(second["stack"]["title"], "Demo stack")
        # Each MR is diffed against its own base, so the second page shows only b.py.
        self.assertEqual(list(second["files"]), ["b.py"])
        self.assertIn('url=mr-11/index.html', (out / "index.html").read_text())
        written = json.loads((out / "stack.json").read_text())
        self.assertEqual([i["dir"] for i in written["items"]], ["mr-11", "mr-12"])

    def test_the_render_stack_command_works_from_the_command_line(self) -> None:
        out = self.work / "cli-out"
        proc = subprocess.run(
            [sys.executable, str(Path(code_map.__file__)), "render-stack", str(self.manifest()), "--out-dir", str(out)],
            capture_output=True, text=True,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertTrue((out / "mr-12" / "index.html").is_file())

    def test_a_missing_spec_renders_a_pending_page_when_allowed(self) -> None:
        manifest = self.manifest()
        (self.work / "two.json").unlink()
        out = self.work / "out"
        stack.render_stack(manifest, out, allow_pending=True, themes_dir=None, fonts={"ui": [], "code": []}, browser_zoom=1.0)
        pending = code_map.extract_payload((out / "mr-12" / "index.html").read_text())
        self.assertTrue(pending["pending"])
        self.assertEqual(pending["nodes"], [])
        self.assertEqual([i["ready"] for i in pending["stack"]["items"]], [True, False])
        written = json.loads((out / "stack.json").read_text())
        self.assertEqual([i["ready"] for i in written["items"]], [True, False])
        self.assertEqual(written["manifest"], str(manifest.resolve()))
        with self.assertRaises(code_map.SpecError):
            stack.render_stack(manifest, self.work / "strict", themes_dir=None, fonts={"ui": [], "code": []}, browser_zoom=1.0)

    def test_refresh_renders_only_specs_that_changed_and_now_pass(self) -> None:
        manifest = self.manifest()
        two = (self.work / "two.json").read_text()
        (self.work / "two.json").unlink()
        out = self.work / "out"
        opts = {"themes_dir": None, "fonts": {"ui": [], "code": []}, "browser_zoom": 1.0}
        stack.render_stack(manifest, out, allow_pending=True, **opts)
        self.assertEqual(stack.refresh_stack(out, **opts), [])
        (self.work / "two.json").write_text("{ broken")
        self.assertEqual(stack.refresh_stack(out, **opts), [])  # an unfinished file stays pending
        (self.work / "two.json").write_text(two)
        self.assertEqual(stack.refresh_stack(out, **opts), ["mr-12"])
        page = code_map.extract_payload((out / "mr-12" / "index.html").read_text())
        self.assertFalse(page.get("pending"))
        self.assertTrue(json.loads((out / "stack.json").read_text())["items"][1]["ready"])
        self.assertEqual(stack.refresh_stack(out, **opts), [])

    def test_a_summary_added_to_the_manifest_reaches_stack_json_without_a_spec_change(self) -> None:
        manifest = self.manifest()
        out = self.work / "out"
        opts = {"themes_dir": None, "fonts": {"ui": [], "code": []}, "browser_zoom": 1.0}
        stack.render_stack(manifest, out, allow_pending=True, **opts)
        data = json.loads(manifest.read_text())
        data["items"][1]["summary"] = "Adds the b module."
        manifest.write_text(json.dumps(data))
        self.assertEqual(stack.refresh_stack(out, **opts), [])
        self.assertEqual(json.loads((out / "stack.json").read_text())["items"][1]["summary"], "Adds the b module.")

    def test_risk_shows_pending_then_arrives_later_without_a_spec_change(self) -> None:
        manifest = self.manifest()
        data = json.loads(manifest.read_text())
        data["risk"] = True
        manifest.write_text(json.dumps(data))
        out = self.work / "out"
        opts = {"themes_dir": None, "fonts": {"ui": [], "code": []}, "browser_zoom": 1.0}
        stack.render_stack(manifest, out, **opts)
        page = code_map.extract_payload((out / "mr-12" / "index.html").read_text())
        self.assertEqual(page["stack"]["items"][1]["risk"], {"pending": True})
        risk = {"level": "medium", "attention": "Should review", "jev": "medium", "reason": "New webhook route."}
        data["items"][1]["risk"] = risk
        manifest.write_text(json.dumps(data))
        self.assertEqual(stack.refresh_stack(out, **opts), [])
        written = json.loads((out / "stack.json").read_text())
        self.assertEqual(written["items"][1]["risk"], risk)
        self.assertEqual(written["items"][0]["risk"], {"pending": True})

    def test_a_stack_without_risk_carries_no_risk_chip(self) -> None:
        out = self.work / "out"
        stack.render_stack(self.manifest(), out, themes_dir=None, fonts={"ui": [], "code": []}, browser_zoom=1.0)
        self.assertIsNone(json.loads((out / "stack.json").read_text())["items"][0]["risk"])

    def test_a_spec_diffed_against_the_wrong_base_is_refused(self) -> None:
        manifest = self.manifest()
        data = json.loads(manifest.read_text())
        wrong = self.spec(self.base, self.two, "b.py", "Two")  # diffed against main, not against MR 11
        (self.work / "two.json").write_text(json.dumps(wrong))
        manifest.write_text(json.dumps(data))
        with self.assertRaises(code_map.SpecError) as ctx:
            stack.render_stack(manifest, self.work / "out", themes_dir=None, fonts={"ui": [], "code": []}, browser_zoom=1.0)
        self.assertTrue(any("!12" in e and "base" in e for e in ctx.exception.errors), ctx.exception.errors)


if __name__ == "__main__":
    unittest.main()
