"""Refresh Daiego's assigned GitLab review requests into one Markdown file.

Usage: python3 -I update.py [--out PATH] [--notify]

GitLab is read-only. A failed refresh leaves the previous snapshot untouched. --notify
posts one local macOS notification for newly actionable requests; it does not post to GitLab.
"""

import argparse
import json
import os
import re
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

PROJECT = "butlerinc/butler"
DEFAULT_FILE = Path.home() / ".ai/eve/review-queue.md"
STATUS_ORDER = {"re-review": 0, "pending": 1, "waiting": 2, "draft": 3}
MARKER = re.compile(r"\((re-review|pending); head: ([0-9a-f]+)\).*?\[!(\d+)\]")


def glab(path):
    result = subprocess.run(["glab", "api", path], capture_output=True, text=True, timeout=90)
    if result.returncode:
        raise RuntimeError(f"GitLab read failed for {path}: {result.stderr.strip()}")
    return json.loads(result.stdout)


def pages(request, path):
    page = 1
    while True:
        join = "&" if "?" in path else "?"
        batch = request(f"{path}{join}per_page=100&page={page}")
        if not isinstance(batch, list):
            raise RuntimeError(f"Expected a GitLab list for {path}")
        yield from batch
        if len(batch) < 100:
            break
        page += 1


def fetch_open_requests(request, me):
    path = f"projects/{quote(PROJECT, safe='')}/merge_requests?state=opened&reviewer_username={quote(me, safe='')}"
    return [
        item for item in pages(request, path)
        if item.get("state", "opened") == "opened"
        and item.get("author", {}).get("username") != me
        and any(user.get("username") == me for user in item.get("reviewers", []))
    ]


def fetch_details(request, item, me):
    root = f"projects/{quote(PROJECT, safe='')}/merge_requests/{item['iid']}"
    detail = request(root)
    if detail.get("state") != "opened" or not any(u.get("username") == me for u in detail.get("reviewers", [])):
        return None  # The request was removed while the refresh ran.
    approvals = request(root + "/approvals")
    notes = [n for discussion in pages(request, root + "/discussions") for n in discussion.get("notes", [])]
    approved_by = [entry["user"]["username"] for entry in approvals.get("approved_by", [])]
    return detail, notes, approved_by


def timestamp(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def classify(mr, me, notes, approved_by, now):
    if mr.get("state", "opened") != "opened" or not any(u.get("username") == me for u in mr.get("reviewers", [])):
        return None
    own_actions = [
        n for n in notes if n.get("author", {}).get("username") == me
        and (not n.get("system") or "approved" in n.get("body", "").lower())
    ]
    last_action = max((timestamp(n["created_at"]) for n in own_actions), default=None)
    recent_events = []
    if last_action:
        for n in notes:
            if timestamp(n["created_at"]) <= last_action:
                continue
            author = n.get("author", {}).get("username", "")
            body = n.get("body", "").lower()
            if n.get("system") and author != me and (
                re.search(r"added \d+ commits?", body)
                or ("requested review from" in body and f"@{me.lower()}" in body)
            ):
                recent_events.append(n)
            elif not n.get("system") and author == mr["author"]["username"]:
                recent_events.append(n)
    if me in approved_by and not recent_events:
        return None
    if mr.get("draft"):
        status, action = "draft", "Wait for ready status"
    elif recent_events:
        status, action = "re-review", "Re-review the author's update"
    elif last_action:
        status, action = "waiting", "Follow up on your review when the author responds"
    else:
        status, action = "pending", "Review"
    return {
        "iid": mr["iid"], "title": mr["title"], "url": mr["web_url"],
        "author": mr["author"]["username"], "head": mr["sha"],
        "updated_at": mr["updated_at"], "status": status, "action": action,
        "actionable": status in ("pending", "re-review"),
        "ci": (mr.get("head_pipeline") or {}).get("status", "none"),
        "conflicts": bool(mr.get("has_conflicts")),
    }


def render(items, me, now):
    items = sorted(items, key=lambda item: (STATUS_ORDER[item["status"]], -timestamp(item["updated_at"]).timestamp()))
    lines = [
        "---", "title: Review queue", "tags: [eve, reviews]",
        f"updated: {now.isoformat(timespec='seconds')}", f"reviewer: {me}", "source: GitLab", "---", "",
        "# Assigned review requests", "",
        "Only open MRs with you as a requested reviewer. This snapshot is read-only toward GitLab; refresh it with `/review-queue update`.",
        "A green pipeline is not an approval recommendation. Drafts and MRs you have already approved do not need a new review unless a later request or update reopens them.", "",
    ]
    for status, heading in (("re-review", "Re-review"), ("pending", "Pending review"), ("waiting", "Waiting on author"), ("draft", "Drafts")):
        subset = [item for item in items if item["status"] == status]
        lines.extend((f"## {heading} ({len(subset)})", ""))
        for item in subset:
            title = item["title"].replace("\n", " ").replace("[", "\\[").replace("]", "\\]")
            ci = f"CI: {item['ci']}"
            if item["conflicts"]:
                ci += "; conflicts"
            lines.append(
                f"- [ ] ({status}; head: {item['head']}) {item['action']} "
                f"[!{item['iid']}]({item['url']}) {title} — by {item['author']} — {ci} — updated {item['updated_at']}"
            )
        if not subset:
            lines.append("No MRs in this state.")
        lines.append("")
    return "\n".join(lines)


def new_alerts(items, previous):
    known = {(int(iid), status, head) for status, head, iid in MARKER.findall(previous)}
    return [i for i in items if i["actionable"] and (i["iid"], i["status"], i["head"]) not in known]


def refresh(path=DEFAULT_FILE, request=glab, now=None):
    path = Path(path)
    now = now or datetime.now(timezone.utc)
    previous = path.read_text() if path.exists() else ""
    me = request("user")["username"]
    requests = fetch_open_requests(request, me)
    with ThreadPoolExecutor(max_workers=6) as pool:
        details = list(pool.map(lambda item: fetch_details(request, item, me), requests))
    items = [classify(detail, me, notes, approved_by, now) for result in details if result
             for detail, notes, approved_by in [result]]
    items = [item for item in items if item is not None]
    content = render(items, me, now)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(dir=path.parent, prefix=".review-queue-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as output:
            output.write(content)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
    return items, new_alerts(items, previous)


def notify(items):
    if not items:
        return
    message = f"{len(items)} new review request{'s' if len(items) != 1 else ''}: " + ", ".join(f"!{item['iid']}" for item in items[:5])
    script = f"display notification {json.dumps(message)} with title {json.dumps('Review queue')}"
    subprocess.run(["osascript", "-e", script], check=True, capture_output=True, text=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=DEFAULT_FILE)
    parser.add_argument("--notify", action="store_true", help="Notify locally only about newly actionable requests")
    args = parser.parse_args()
    items, alerts = refresh(args.out)
    if args.notify:
        notify(alerts)
    actionable = [item for item in items if item["actionable"]]
    print(f"Updated {args.out}: {len(actionable)} need review, {len(alerts)} newly actionable, {len(items)} tracked.")
    for item in sorted(actionable, key=lambda i: (STATUS_ORDER[i["status"]], -timestamp(i["updated_at"]).timestamp())):
        print(f"!{item['iid']} {item['author']} {item['status']}: {item['title']} ({item['url']})")


if __name__ == "__main__":
    main()
