"""Tests for the background MR risk job that fills a stack's risk chips."""

import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import code_map_risk as risk  # noqa: E402


class CombineTests(unittest.TestCase):
    def test_an_always_human_path_is_high_whatever_jev_says(self) -> None:
        self.assertEqual(risk.combine(["devops/x.tf"], "low", 10, "low"), "high")

    def test_a_large_change_or_high_reach_raises_one_step_each(self) -> None:
        self.assertEqual(risk.combine([], "low", 1200, "low"), "medium")
        self.assertEqual(risk.combine([], "low", 1200, "high"), "high")
        self.assertEqual(risk.combine([], "medium", 50, "high"), "high")

    def test_medium_reach_lifts_low_but_not_medium(self) -> None:
        self.assertEqual(risk.combine([], "low", 50, "medium"), "medium")
        self.assertEqual(risk.combine([], "medium", 50, "medium"), "medium")

    def test_no_classifier_and_no_deciding_path_is_unknown(self) -> None:
        self.assertEqual(risk.combine([], None, 50, "low"), "unknown")

    def test_without_jev_the_size_and_reach_rules_still_set_a_floor(self) -> None:
        self.assertEqual(risk.combine([], None, 50, "medium"), "medium")
        self.assertEqual(risk.combine([], None, 1500, "high"), "high")

    def test_attention_follows_the_level_and_needs_green_ci_to_skip_review(self) -> None:
        self.assertEqual(risk.attention("high", "success"), "Needs review")
        self.assertEqual(risk.attention("unknown", "success"), "Needs review")
        self.assertEqual(risk.attention("medium", "success"), "Should review")
        self.assertEqual(risk.attention("low", "success"), "Don't need review")
        self.assertEqual(risk.attention("low", "failed"), "Should review")


class FakeRunner:
    def __init__(self, results: dict[int, dict]) -> None:
        self.results = results
        self.seen: list[int] = []

    def assess(self, item: dict, repo: Path) -> dict:
        self.seen.append(item["iid"])
        return self.results[item["iid"]]


class RunStackTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        (self.dir / "repo").mkdir()
        for iid in (1, 2):
            (self.dir / f"mr-{iid}.json").write_text(json.dumps({"repo": str(self.dir / "repo")}))
        self.manifest = self.dir / "manifest.json"
        self.manifest.write_text(json.dumps({
            "title": "S",
            "items": [
                {"iid": 1, "base": "a", "head": "b", "spec": "mr-1.json", "pipeline": "success"},
                {"iid": 2, "base": "b", "head": "c", "spec": "mr-2.json", "pipeline": "success",
                 "risk": {"level": "low", "attention": "Don't need review", "reason": "kept"}},
            ],
        }))

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_the_job_marks_risk_requested_and_fills_only_missing_results(self) -> None:
        runner = FakeRunner({1: {"level": "medium", "attention": "Should review", "reason": "r"}})
        done = risk.run_stack(self.manifest, runner=runner, jobs=1)
        data = json.loads(self.manifest.read_text())
        self.assertTrue(data["risk"])
        self.assertEqual(data["items"][0]["risk"]["level"], "medium")
        self.assertEqual(data["items"][1]["risk"]["reason"], "kept")
        self.assertEqual(runner.seen, [1])
        self.assertEqual(done, [1])

    def test_a_result_written_late_keeps_summaries_edited_meanwhile(self) -> None:
        gate = threading.Event()

        class SlowRunner(FakeRunner):
            def assess(inner, item: dict, repo: Path) -> dict:
                gate.wait(5)
                return {"level": "low", "attention": "Should review", "reason": "late"}

        thread = threading.Thread(target=risk.run_stack, args=(self.manifest,), kwargs={"runner": SlowRunner({}), "jobs": 1})
        thread.start()
        for _ in range(100):  # wait until the job has taken the manifest once
            if json.loads(self.manifest.read_text()).get("risk"):
                break
            threading.Event().wait(0.02)
        with risk._locked(self.manifest) as data:  # an edit made the way the page tools make it, under the lock
            data["items"][0]["summary"] = "written meanwhile"
        gate.set()
        thread.join(10)
        data = json.loads(self.manifest.read_text())
        self.assertEqual(data["items"][0]["summary"], "written meanwhile")
        self.assertEqual(data["items"][0]["risk"]["reason"], "late")

    def test_a_failed_assessment_becomes_an_unknown_result_that_needs_review(self) -> None:
        class Boom(FakeRunner):
            def assess(inner, item: dict, repo: Path) -> dict:
                raise RuntimeError("git exploded")

        risk.run_stack(self.manifest, runner=Boom({}), jobs=1)
        result = json.loads(self.manifest.read_text())["items"][0]["risk"]
        self.assertEqual((result["level"], result["attention"]), ("unknown", "Needs review"))
        self.assertIn("git exploded", result["reason"])


class JevRetryTests(unittest.TestCase):
    def test_an_oversized_request_is_retried_with_a_shorter_diff(self) -> None:
        sizes: list[int] = []

        def fake_run(cmd, **_kwargs):
            sizes.append(len(json.loads(Path(cmd[-1]).read_text())["diff"]))
            answer = {"available": False, "reason": "TypeSafe returned HTTP 400."} if len(sizes) == 1 else {
                "available": True, "risk": "medium", "confidence": 0.7}
            return type("P", (), {"stdout": json.dumps(answer), "stderr": ""})()

        runner = risk.ScriptRunner.__new__(risk.ScriptRunner)
        runner.scripts = Path("/nowhere")
        original_git, original_run = risk._git, risk.subprocess.run
        risk._git = lambda *_args: "x" * 150_000
        risk.subprocess.run = fake_run
        try:
            answer = runner._jev({"base": "a", "head": "b"}, Path("."), [], 10, "", [])
        finally:
            risk._git, risk.subprocess.run = original_git, original_run
        self.assertEqual(answer["risk"], "medium")
        self.assertGreater(sizes[0], sizes[1])


class StackReadyTests(unittest.TestCase):
    def test_the_job_waits_until_every_page_is_ready(self) -> None:
        self.assertFalse(risk.stack_ready({"items": [{"ready": True}, {"ready": False}]}))
        self.assertTrue(risk.stack_ready({"items": [{"ready": True}, {"ready": True}]}))
        self.assertFalse(risk.stack_ready({"items": []}))


if __name__ == "__main__":
    unittest.main()
