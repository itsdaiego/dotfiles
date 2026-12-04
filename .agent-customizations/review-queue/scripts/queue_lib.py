"""Shared paths for the autonomous reviewer and its review runner."""

import os

SKILL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REVIEWS_DIR = os.path.expanduser("~/Code/.claude/code-reviews")
WORK_DIR = os.path.join(REVIEWS_DIR, "queue")
RESULTS_DIR = os.path.join(WORK_DIR, "results")
LOGS_DIR = os.path.join(WORK_DIR, "logs")
ADVERSARIAL_DIR = os.path.join(WORK_DIR, "adversarial")
QUEUE_FILE = os.path.join(WORK_DIR, "queue.json")
BUTLER_REPO = os.path.expanduser("~/Documents/code-stuff/eve/butler")
