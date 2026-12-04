"""Focused tests for the file-backed review queue."""

import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

import launchd
import update

ME = "dyego.rodrigo"
NOW = datetime(2026, 12, 4, 15, 0, tzinfo=timezone.utc)


def mr(iid=123, **overrides):
    value = {
        "iid": iid,
        "title": "Keep lead status current",
        "web_url": f"https://example.test/review/{iid}",
        "author": {"username": "shiva.eve"},
        "reviewers": [{"username": ME}],
        "sha": "abcdef0123456789",
        "draft": False,
        "has_conflicts": False,
        "head_pipeline": {"status": "success"},
        "updated_at": "2026-12-04T12:00:00Z",
    }
    value.update(overrides)
    return value


def note(author, created_at, body="Reviewed", system=False):
    return {"author": {"username": author}, "created_at": created_at, "body": body, "system": system}


class ReviewQueueTest(unittest.TestCase):
    def test_paginates_and_keeps_only_open_requests_assigned_to_me(self):
        calls = []
        first_page = [mr(i) for i in range(1, 101)]
        second_page = [mr(101), mr(102, reviewers=[{"username": "acwang"}])]

        def request(path):
            calls.append(path)
            return first_page if "&page=1" in path else second_page

        result = update.fetch_open_requests(request, ME)
        self.assertEqual([item["iid"] for item in result], list(range(1, 102)))
        self.assertEqual(len(calls), 2)
        self.assertTrue(all("reviewer_username=dyego.rodrigo" in path for path in calls))

    def test_pending_when_only_bots_and_other_people_reviewed(self):
        result = update.classify(
            mr(), ME,
            [note("devin-service-account", "2026-12-04T13:00:00Z"), note("acwang", "2026-12-04T13:00:00Z")],
            approved_by=[], now=NOW,
        )
        self.assertEqual(result["status"], "pending")
        self.assertEqual(result["action"], "Review")

    def test_comment_without_new_commit_is_waiting_not_a_new_alert(self):
        result = update.classify(
            mr(), ME, [note(ME, "2026-12-04T13:00:00Z")], approved_by=[], now=NOW,
        )
        self.assertEqual(result["status"], "waiting")
        self.assertFalse(result["actionable"])

    def test_new_commit_or_review_request_after_my_comment_needs_re_review(self):
        for body in ("added 1 commit", f"requested review from @{ME}"):
            with self.subTest(body=body):
                result = update.classify(
                    mr(), ME,
                    [note(ME, "2026-12-04T12:00:00Z"), note("shiva.eve", "2026-12-04T14:00:00Z", body, True)],
                    approved_by=[], now=NOW,
                )
                self.assertEqual(result["status"], "re-review")
                self.assertTrue(result["actionable"])

    def test_approved_without_new_request_is_not_owed(self):
        self.assertIsNone(update.classify(mr(), ME, [], approved_by=[ME], now=NOW))

    def test_new_request_after_approval_is_owed_again(self):
        result = update.classify(
            mr(), ME,
            [note(ME, "2026-12-04T12:00:00Z", "approved", True),
             note("shiva.eve", "2026-12-04T14:00:00Z", f"requested review from @{ME}", True)],
            approved_by=[ME], now=NOW,
        )
        self.assertEqual(result["status"], "re-review")

    def test_render_contains_author_action_ci_and_source_link(self):
        item = update.classify(mr(), ME, [], approved_by=[], now=NOW)
        text = update.render([item], ME, NOW)
        self.assertIn("## Pending review", text)
        self.assertIn("by shiva.eve", text)
        self.assertIn("Review", text)
        self.assertIn("CI: success", text)
        self.assertIn("[!123](https://example.test/review/123)", text)

    def test_failed_refresh_preserves_last_good_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "review-queue.md"
            path.write_text("last good snapshot\n")
            with self.assertRaises(RuntimeError):
                update.refresh(path, request=lambda path: (_ for _ in ()).throw(RuntimeError("GitLab unavailable")), now=NOW)
            self.assertEqual(path.read_text(), "last good snapshot\n")

    def test_scheduler_runs_file_refresh_without_a_server(self):
        plist = launchd.make_plist(30)
        self.assertEqual(plist["StartInterval"], 1800)
        self.assertIn("--notify", plist["ProgramArguments"])
        self.assertNotIn("serve.py", " ".join(plist["ProgramArguments"]))
        self.assertNotIn("KeepAlive", plist)

    def test_notifications_only_include_newly_actionable_requests(self):
        current = [update.classify(mr(123), ME, [], approved_by=[], now=NOW)]
        prior = "- [ ] (pending; head: abcdef0123456789) Review [!123](https://example.test/review/123)\n"
        self.assertEqual(update.new_alerts(current, prior), [])
        self.assertEqual(update.new_alerts(current, ""), current)


if __name__ == "__main__":
    unittest.main()
