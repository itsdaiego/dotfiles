---
name: review-queue
description: >-
  Keep Daiego's assigned GitLab MR reviews in a shared Markdown file. Use for /review-queue,
  /review-queue update, "review queue update", "what MRs do I need to review", "what reviews are pending",
  or when Daiego asks to be reminded about his assigned code reviews. Refresh GitLab before answering.
---

# Review queue

This is a file-backed tracker for **open MRs that explicitly request Daiego as a reviewer**. It is separate from the full [[brain]] sweep and from the on-call note. It does not include every teammate MR, Daiego's own MRs, or an MR where Daiego is only an assignee. GitLab is the source of truth for membership and review activity. The file is a snapshot, not a place to assign reviewers or store review comments.

## Safety

Refreshes use read-only GitLab API calls. Never approve, comment, resolve a thread, push, or edit an MR from this skill. An MR shown in the file is not an approval recommendation. Approval still requires Daiego to explicitly ask for that specific MR, and a code review follows `review-mr` and `review-risk` against the current head.

Keep review summaries, report files, and comment bodies out of the shared brain. Store only the MR title, author, status, action, CI, conflicts, head, timestamp, and link. Do not copy customer details or message bodies into it.

## File and update command

The tracker lives at `~/.ai/eve/review-queue.md` so Claude, Codex, and Pi all read the same list. On every request for the queue, run:

```bash
python3 -I ~/.agent-customizations/review-queue/scripts/update.py
```

Read the resulting file before answering. `/review-queue update` (or the `review-queue-update` alias) means refresh now and report what changed. The script queries the authenticated GitLab user, paginates open MRs with that user as a requested reviewer, verifies the current reviewer list, and reads approvals and **all pages** of discussions. It writes the Markdown snapshot atomically. A failed GitLab read leaves the last good file unchanged; report the error and the snapshot's `updated` time rather than presenting it as current.

The script marks an MR:

- **Pending review:** Daiego has not left a review comment or approval. Bot reviews and teammates' comments do not count as Daiego's review.
- **Re-review:** the author pushed a commit, replied, or requested review again after Daiego's last action. A new request after an approval reopens the action.
- **Waiting on author:** Daiego commented, and no later author update needs another pass. Keep it visible, but do not ping again for the same head and state.
- **Draft:** visible for awareness, but not an actionable review until it is marked ready.

An approved MR without a later author update or re-request disappears from the active list. Merged, closed, and unassigned MRs disappear on the next refresh. Each line includes a concrete next action, MR link, title, author, CI, conflicts, update time and exact head. Do not infer `can approve` from a green pipeline, a risk tier, or the absence of a comment.

## Reminders

When reporting the queue, lead with the **Re-review** and **Pending review** sections. Tell Daiego which MRs newly need attention, with their authors and links; include waiting and drafts only when useful. Use `table-view` for multiple rows and label each MR with its title and author unless those are columns in the table. Do not claim to have reviewed code just because the tracker fetched its status.

For local macOS notifications when new actionable items appear, use `update.py --notify`. It only notifies on a newly tracked pending request or a new status/head; an unchanged refresh does not notify again. The optional file-only launchd job runs that command every 30 minutes without a server or UI:

```bash
python3 -I ~/.agent-customizations/review-queue/scripts/launchd.py install
python3 -I ~/.agent-customizations/review-queue/scripts/launchd.py status
python3 -I ~/.agent-customizations/review-queue/scripts/launchd.py uninstall
```

Install the job **only from the primary dotfiles checkout after this skill has been merged there**, so the launchd script path is durable. The script never sends Slack messages or email. If no schedule is installed, reminders happen when Daiego invokes this skill; do not imply background monitoring is running.

For a full review, use `review-mr` on the selected MR. Its local report lives at `~/Code/.claude/code-reviews/MR-<iid>-review.md`. Run `review-risk` as required by that skill; the queue itself is not a substitute for the review or the risk assessment.
