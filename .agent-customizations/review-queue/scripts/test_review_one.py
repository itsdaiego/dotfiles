"""Tests for review-queue result normalization."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import review_one


class ReviewRunnerTest(unittest.TestCase):
    def test_default_runner_does_not_read_or_write_dashboard(self):
        with patch("sys.argv", ["review_one.py", "123"]), patch.object(
            review_one, "run", return_value="result.json"
        ) as run, patch("builtins.open", side_effect=AssertionError("dashboard used")):
            review_one.main()
        run.assert_called_once_with(123, "claude")


class ReviewRiskResultTest(unittest.TestCase):
    def normalize(self, review):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "result.json"
            path.write_text(json.dumps(review))
            review_one.attach_review_risk(path)
            return json.loads(path.read_text())

    def test_preserves_valid_review_risk(self):
        review = {
            "review_risk": {
                "available": True,
                "risk": "low",
                "reason": "Localized presentation change.",
            }
        }

        self.assertEqual(self.normalize(review), review)

    def test_marks_missing_review_risk_unavailable(self):
        result = self.normalize({"iid": 123})

        self.assertFalse(result["review_risk"]["available"])
        self.assertIn("did not return", result["review_risk"]["reason"])

    def test_rejects_invalid_risk_level(self):
        result = self.normalize(
            {"review_risk": {"available": True, "risk": "critical"}}
        )

        self.assertFalse(result["review_risk"]["available"])
        self.assertIn("invalid risk level", result["review_risk"]["reason"])


if __name__ == "__main__":
    unittest.main()
