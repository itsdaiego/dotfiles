---
name: brain-oncall
description: Keep a plain Markdown file of Daiego's oncall items with verified functional Intake impact or explicit Intake incident ownership. Default to the current ISO calendar week and preserve earlier history. Explicit user date windows override the view for that request. Use when Daiego runs /brain-oncall, asks to be "kept on" oncall-intake things for a stretch ("until Friday"), or wants a running note file of oncall-intake items distinct from the live dashboard and from the full /brain sweep.
---

# Brain oncall

Narrower, file-based sibling of [[brain]], scoped only to oncall-intake. Where the
`oncall-intake` skill polls Slack every 5 minutes into `~/ai/eve/oncall-intake/pings.json`
(no leading dot — a separate directory from this one) and serves a live dashboard, this
skill keeps a hand-maintained Markdown note at `~/.ai/eve/oncall-intake-brain.md` — same
family as `~/.ai/eve/brain.md` / `log.md`. No JSON, no server, no poller: adding or closing
an item means editing this one file.

## When to use this vs. the other two

- **oncall-intake** (dashboard skill): "who pinged me", "what's pending", move an item
  between pending/doing/done. Live, automatic, per-ping, backed by `pings.json`.
- **brain** / **brain-update**: the full cross-service sweep and the general shared to-do
  file at `~/.ai/eve/brain.md`.
- **brain-oncall** (this skill): Daiego asked to be kept posted on oncall-intake-flavored
  items for a bounded stretch ("until Friday", "this week") and wants them noted in one
  file he can read back later, separate from the live dashboard's rolling state and from
  the general brain.

## Incident ownership and execution

Use one subagent owner per distinct eligible incident. Give P1 and P2 work the first execution slots, then P3, P4, P5, and unrated work. Keep display sorting separate from execution priority. Respect the host concurrency limit and queue the remaining incidents. Each queued incident gets its own owner when a slot opens.

Deduplicate alerts, bug reports, and production reports about the same incident. One incident can have several observations, but it has one subagent owner and one work record. Use a dedicated Devin implementation thread for code work and link any separate Wall-E diagnosis thread. Do not create competing writers or assign unrelated incidents to one owner.

Each owner must read `walle-chat`. Use Devin `<@U0CFWCNMY0H>` for code implementation, implementation tests, long-running coding, and MR creation/fixes. Use Wall-E `<@U0AF0Q79FA7>` for diagnosis/read-only investigation. All bot communication stays only in private `#walle-dyego` (`C0C0YFLFUR4`), with distinct incident-scoped, same-bot threads. The owner or its isolated integration worker sends the Devin mention directly through `slack_send_message`, including Wall-E diagnosis links and the complete task. Wall-E cannot start Devin; never ask it to invoke or ping Devin. Reuse an existing incident thread for that bot; never silently switch bots inside a thread. Link the diagnosis and implementation threads, verify earlier preparation is no longer actively writing, and preserve its uncommitted artifacts before handoff. Never duplicate an unanswered request. Do not post publicly or contact customers. Every bot message requires one summary under 3,000 characters plus at most one uploaded file, no numbered or multipart reports, and short-summary-only or stop if upload fails. Read substantive replies and attachments; an acknowledgement is not a fix.

Record each subagent owner, private thread permalink, real Linear issue ID/link, last status check, next action, and blocker. The parent coordinator is the sole writer of the shared on-call note. Owners return source-linked evidence to that parent. An owner must report a required user decision immediately when discovered, including the exact question, recommendation/trade-off, built versus proposed work, and independent work that can continue. The parent must notify Daiego immediately, without waiting for the full report or the next status request. Ordinary technical preparation is not a user-decision blocker.

Each owner maintains the matching Linear workflow status under Daiego’s standing authorization for this on-call workflow. Resolve the actual team states and reread the issue immediately before writing. Move a verified matching unstarted issue (Backlog, Triage, or Todo according to its actual team workflow) to the team’s actual In Progress state when concrete investigation or implementation starts. An unstarted Backlog label is not a reason to leave active work stale or ask for permission already granted. Dispatch, assignment, or a bot acknowledgement alone is insufficient; recorded investigation findings can support the transition. Verify the result with a fresh read. Record the old/new status and change time. Preserve a later valid state. Do not modify unrelated fields or assign coworkers. Report missing permission or an ambiguous match instead of inventing a ticket ID.

Do not reopen a Done code ticket solely for a separate new configuration or customer follow-up. Report the need for a linked follow-up issue and obtain creation authorization when needed. Do not mark an incident Done merely because its code merged if tracked work remains. Do not move valid review or blocked states backward for cosmetic hygiene.

Ordinary coordination authorization covers private bot coordination and necessary progress-status updates only. The explicitly authorized scheduled autonomous code mode below additionally permits tested fixes, atomic commits, feature-branch pushes and MR publication. Outside that mode or another explicit task authorization, commits, pushes and new MRs still need permission. Approvals, merges, deployment, live configuration/data changes, customer/job replays, paid tests and charges remain separately gated. Fix preparation must follow regression-first tests, exact-head verification, and the applicable MR-risk and model-facing eval rules. A read-only inventory request does not dispatch work or change external statuses.

## Scheduled autonomous code mode

Daiego authorized a recurring check every 2 hours on December 14, 2026. Each run resolves the current Monday–Sunday window and scans only #prod-alerts, #intake-alerts and #bug-report, including relevant pings, replies, new recurrence alerts and explicit handovers. Preserve the strict Intake-impact and alert-date/handover gates. Read the live note and in-flight work before dispatch. Do not restart older unrelated work or duplicate an active owner, bot request, ticket, branch or MR.

In this explicitly authorized mode, code incidents may proceed through focused failing regressions, minimal fixes, green checks, atomic commits, matching feature-branch publication, and opening or updating a merge request. Create a real linked incident ticket when necessary after duplicate discovery, and resolve its actual ID before a writable task checkout. Delegate implementation directly to Devin in private #walle-dyego, never through Wall-E. Preserve one implementation writer per incident and existing MR source-branch ownership. Use current-head risk, blast-radius, test and eval evidence; do not publish client eval data. Do not force-push or push the default branch.

This standing code authorization does not choose product policy or override an explicit per-incident pause, unresolved scoring contract, or other narrower user hold. Notify Daiego immediately for a genuine behavior/scope/cost decision or non-code intervention, including scoring-policy choices, operational runbook execution, corrupted-data repair, misconfigured accounts, Jenny setup, customer configuration, permissions or an operational release. Treat these as human-input items in every Pi profile. Investigate safely read-only, but do not execute live runbooks, data repairs or account/configuration writes without immediate confirmation of the exact proposed action. Do not guess those choices to keep automation moving. Continue independent safe technical preparation. Exact-command confirmation is still required immediately before any deployed-environment or infrastructure write. No automatic approvals, merges, deployments, live configuration/data changes, customer replays/contact, or new billed experiments are authorized.

Keep the parent as the only shared-note writer. Record each incident’s dates, owner, same-bot private thread, Linear state, MR/head/CI and next action. Use the host concurrency limit and prioritize P1/P2 execution. When a run overlaps existing work, inspect that work instead of starting a competing writer. If the guarded Pi runner returns 70 or 75, stop and report the error; do not retry around the guard.

Quiet runs update the durable note without routine human pings or run-level Slack reports. Notify Daiego only for a required decision or non-code intervention. If the host requires a completion summary, keep it to one short non-actionable line without a mention. Reports and progress tables shown on request must include alert and handover dates, preserve historical work separately, and distinguish proposed, tested, published, merged and deployed states.

## File

`~/.ai/eve/oncall-intake-brain.md`. Frontmatter:

```yaml
---
title: Oncall-intake brain
tags: [eve, oncall-intake]
timezone: America/Sao_Paulo
week: YYYY-Www
window_start: "YYYY-MM-DDT00:00:00-03:00"
window_end_exclusive: "YYYY-MM-DDT00:00:00-03:00"
updated: null
coverage_status: partial
coverage:
  - channel: intake-alerts
    checked_at: null
    covered_from: null
    covered_through: null
    includes_replies_to_older_threads: false
  - channel: prod-alerts
    checked_at: null
    covered_from: null
    covered_through: null
    includes_replies_to_older_threads: false
  - channel: bug-report
    checked_at: null
    covered_from: null
    covered_through: null
    includes_replies_to_older_threads: false
---
```

Resolve the current ISO calendar week on every run in the user's local timezone,
`America/Sao_Paulo` here. Store its ISO week-year and week number in `week`.
The default window starts Monday at 00:00 inclusive and ends next Monday at 00:00
exclusive. Compute both boundaries in that timezone and store timestamps with offsets.
The example offset above is for `America/Sao_Paulo`; do not reuse it for another timezone.

`updated` records the actual note-write time with an offset. Coverage records what each
channel scan actually checked, including its access time, covered interval, and older-thread
reply coverage. Record missing intervals and access failures in the coverage-gap section.
Use `null` for unknown times. A write or access time does not prove source coverage or
incident activity. Never claim coverage of future time or fill gaps with a later timestamp.
Set `coverage_status` to `complete` only when all 3 channels cover the window start through
a stated cutoff, including replies in older threads. Otherwise keep it `partial` and list
the missing intervals or reply coverage. Complete coverage applies only through that cutoff.

On a week change, roll over automatically before gathering or presenting. Preserve the
outgoing week's frontmatter, Open, Resolved, exclusions, and gaps under a dated historical
week section in this same file. Keep existing History entries in place without nesting or
duplicating them. Move the previous active lines with their original statuses and links.
Create an empty current-week `## Open` and current-week history sections. Compute fresh
boundaries and reset `updated` and coverage to unknown/partial until this run records them.
Never inherit an expired window, stale `updated`, or coverage from the previous week.
Do not ask whether to extend an expired default week. A calendar change never deletes an
item, checks its box, marks it done, or moves it to resolved.

If a legacy note has only `window` and date-only `updated`, preserve those values as
historical metadata. Do not invent precise write or coverage times. Partition its existing
lines into dated history before building the current-week view.

Explicit user dates override the default view only for that request. Resolve phrases such
as "until Friday" into exact local boundaries and state how the end date is interpreted.
Keep that window's metadata, coverage, and sections in a separately dated request-window
section in the same file. A historical request never replaces the standing current-week
default, even if its section was written most recently. The next default run recomputes
the current week.

### Current-week eligibility

Apply this date gate and the mandatory Intake-scope gate before adding to current `## Open`. An incident qualifies only through either:

1. A source alert or bug report raised inside the current Monday–Sunday window. A genuinely new recurrence alert qualifies even if the underlying defect and MR are older. Record the new alert timestamp and also preserve the original report date.
2. An explicit handover of an older incident to Daiego or the current Intake on-call rotation. Record the handover sender, recipient, date, source link, and concrete responsibility transferred. Direct user instructions to take ownership of a named older incident count as a handover and require their own dated evidence.

A recent reply, customer update, ETA/status request to the original owner, implementation update, review, support-card edit, bot digest, metadata refresh, or stale open MR is NOT a handover. A general request to manage the displayed queue does not retroactively make every older row an explicit handover. Do not include old work merely because someone discussed it this week.

MR creation, update, approval, and merge dates do not determine the alert date. An old MR can be relevant to a new current-week alert; a new MR alone cannot make an old incident eligible. Never relabel a follow-up date as the original alert date.

Keep an older incident without a new qualifying alert or explicit handover in history, unchecked and unresolved. Do not dispatch or continue an on-call worker for an ineligible item. Preserve its investigation, private thread and existing legitimate Linear state; scope removal does not authorize reverting status, closing work, or deleting evidence. Other project/customer obligations remain in the general brain. If evidence of handover is missing, exclude it from the active table and state that gap.

For every row, store the qualifying alert date/source, the original report date when older, and the explicit handover date/source or `none verified`. Keep these separate from latest substantive activity, source-access time, `checked_at`, and `updated`. Use real activity only for sorting. Apply the same rule within an explicitly requested window.

## Item format

Same convention as `brain.md`: `- [ ] (<status>; <metadata>) <what it is> — <who/channel> — <YYYY-MM-DD> — [label](url)`. Use `pending` or `in progress` as the first metadata value. Record the source-supported priority as `P1` through `P5`, or `unrated` when no priority is stated. Preserve any source severity marker separately without inventing a priority mapping. Add the Linear ticket id when the item links one. Keep the Slack thread link and add every active GitLab MR link that tracks the work. Record the latest actual source activity time for sorting; the date added or refreshed is not source activity.

## Sections

1. `## Open` contains only unresolved incidents eligible for the current week.
2. `## Resolved` keeps current-week completion history with one line of evidence, newest
   first. These items are never active. This file keeps its own history instead of writing
   into the shared `eve/log.md`.
3. `## Scope exclusions and coverage gaps` records brief linked reasons for excluded
   existing items and candidates whose Intake impact remains unverified. Include scan
   gaps here. These are not active tasks or completed work.
4. `## History` contains clearly dated week sections such as `### 2026-W49`, with their
   original metadata, open statuses, resolved evidence, exclusions, gaps, and source links.
   Keep explicit request windows separately dated here as well. Give historical incident
   records stable anchors so current carry-ins can link back to them.

Deduplicate across all sections by incident identity, Linear ticket, or Slack thread.
A current-week carry-in is one active entry linked to its historical record, not a new
incident. Preserve the historical record's observed status and dates. Add new evidence
with its real date; never rewrite an old unresolved snapshot as if it had already closed.

## Mandatory Intake-scope gate

Before keeping any reactive or proactive candidate, or retaining an existing open item,
read its source and require explicit evidence of at least one of these:

- An impact on Intake new-lead capture, intake voice routing or directory, qualification,
  scoring, or lead CRM push.
- An impact on Intake call ingestion, recording, or telephony.
- An incident that the source explicitly identifies as Intake-owned.

Record the specific supported Intake consequence or incident ownership with its source
link. A channel name, shared author, firm name, `@oncall-intake` mention, shared module,
or ticket prefix alone does not prove functional Intake impact.

Exclude Case Comms outbound workflows, matter or client servicing, general email,
AgentMail or CommsHub provisioning or delivery, document imports or copies, case
operations, and generic desktop updater issues without proven Intake recording impact.
Exclude platform, infrastructure, and other teams' incidents unless the source explicitly
supports Intake impact or Intake incident ownership. A shared component qualifies only
for its specific verified Intake consequence; do not carry its unrelated work into this file.

When scope is unclear, exclude the item from `## Open` and the active Intake table until
verified. Record a brief linked coverage-gap note; do not create a new pending task to
verify scope. Reclassify existing unrelated items as out of scope with a brief linked
exclusion reason. Do not mark them `Done` or move them to `## Resolved`. Preserve real
obligations in the general brain and do not change other queues during this cleanup.

## Gather

Two ways items reach this file:

1. **Reactive.** When Daiego supplies a Slack link or says "track this" / "keep me on
   this", read the specific thread with `slack_read_thread` and apply both the
   alert-date/handover gate and the mandatory Intake-scope gate. For #case-comms-alerts (`C0B0XQPDXPX`), read only a specific
   user-requested source to check actual Intake applicability. That request does not
   authorize scanning the channel or treating its other work as Intake work.
2. **Proactive.** Every run, before answering, scan only these three channels for the
   current-week window, or the explicit window selected for this request. Start at the
   window start unless verified coverage supports an incremental scan. Never use
   `updated` as a scan cursor. Apply both eligibility gates to every candidate:
   - **#prod-alerts** (`C01NBFKGRCP`): read recent messages with `slack_read_channel`.
   - **#bug-report** (`C08SP7E2S90`): read recent messages with `slack_read_channel`.
   - **#intake-alerts** (`C09AFN8BVDJ`): read recent messages with `slack_read_channel`.
   - Keep only source-supported Intake bug reports, production issues, or real anomalies.
     Drop routine bot chatter. No channel is blanket proof of Intake scope.
   - Keep #case-comms-alerts out of the proactive scan.
   - Include new replies inside the window even when their parent thread predates it.
     Reading only newly created channel parents is insufficient. Use available reply-aware
     search or thread reads, and paginate as needed. If tools cannot establish older-thread
     reply coverage, record that limit and mark coverage partial.
   - Read each candidate's surrounding thread before applying both eligibility gates.
     Match by incident, Slack thread permalink, or Linear ticket across current and
     historical sections. Refresh the existing record when evidence changes.
   - Record actual per-channel coverage times and missing intervals. An unavailable source
     leaves a gap; it does not establish that there were no incidents.

For every item, reactive or proactive, summarize in one line: what broke or was reported,
which firm(s) and any CARR/impact figure stated, priority if stated, the Linear ticket if
one is linked, and WALL-E's triage verdict if it posted one (root cause, suggested
fix/owner). Wall-E private investigations can supplement evidence when the original
incident passes the Intake-scope gate. Incident owners coordinate only in their dedicated
private threads under the execution rules above. Read-only inventory never dispatches
work or changes external statuses. Repeated automated summaries alone do not establish
current-week activity.

### Keep the live note current

Before answering any `brain-oncall` request, resolve the window and perform any required
rollover. Apply the time and scope gates to candidates and existing current open items.
Then update `~/.ai/eve/oncall-intake-brain.md` with findings, honest coverage, and confirmed
status changes. This applies even when Daiego only asks for an explanation or a table.
Update an existing item when evidence changes; do not add a duplicate. Move an item to
`## Resolved` only when the tracked Intake work is complete. A merged Intake MR can close
the code portion. Keep an eligible item open only for remaining verified Intake work, and
record the completed part and remaining action. Generic unrelated customer follow-up must
not remain as Intake work. Update `updated:` with the actual write time after each change.
If neither evidence, coverage, nor the week changes, leave the note unchanged.

Classify each open item from live evidence:

- `pending`: no concrete execution has started. An assignee, triage status, suggested fix, or investigation request alone is still pending.
- `in progress`: concrete work has started. Examples include an active branch or MR, tests or implementation underway, submitted carrier or vendor setup, a partial data repair, deployment work, or an active investigation with recorded findings.

When execution status is unclear for an item that passes the scope gate, use `pending`. Re-evaluate the status on every refresh. Keep the status as the first parenthetical value in the file. Do not reduce urgency or priority because work has started. Keep `## Open` in the same order as the table specified under `Present`.

### Suggested owner

Work out who should take each item, in this order, and record it:

1. The assignee on the linked Linear issue, if any.
2. A name WALL-E's triage or the thread itself names as suggested owner/next step.
3. A clear subject-matter fit from recent context (e.g. a LeadDocket write-back bug points
   to whoever owns that integration this week, per [[eve/brain]]).
4. Otherwise `@oncall-intake` (nobody more specific has claimed it yet).

Add it under `## Open` in the specified sort order with the thread permalink, owner,
and actual source activity time. Update `updated:` in the frontmatter.

## Closing an item

When Daiego confirms the tracked Intake work is done, or GitLab/Linear shows it shipped
or closed, check for remaining verified Intake work. If none remains, move the line to
`## Resolved` with the evidence (a merged MR, a Linear status, Daiego's own "done").
Keep unrelated customer follow-up out of the Intake table. Out-of-scope work belongs in
`## Scope exclusions and coverage gaps`, never in `## Resolved` merely for being excluded.

## Present

After gathering, state the active week or explicit request window and its timezone.
Report coverage limits and the actual scanned-through times. Render only that window's
eligible open items as one table. Do not restate the bullet list or include historical open
items by default. Historical and current-week resolved records remain history, not active
rows. Show an earlier window only when the user explicitly requests it.

Sort the rows in this exact order:

1. Group `Pending` first, then `In progress`.
2. Within each status, order priority `P1`, `P2`, `P3`, `P4`, `P5`, then `unrated`.
3. Within each priority, put the newest actual source activity first.
4. Exclude `## Resolved`, `## Scope exclusions and coverage gaps`, and `## History` from the active table.

Use the latest actual source activity time, never the time when the item was added, refreshed, or rechecked. Keep unsupported priority as `unrated`; do not invent priority or lower urgency because work is already in progress. Pick the format the same way [[brain]] does, using the `table-view` skill's rule:

- **Rendered client (default when unsure):** GFM pipe table, each link as a Markdown link.
- **Plain terminal:** ASCII box table, long text wrapped onto following rows, each URL printed on a continuation row below its item.

The first column must be `Status`, not a checkbox. EVERY on-call table, including a compact progress table, must show `Alert date` and `Handover date`. Use explicit calendar dates in the stated timezone; never hide dates behind links or relative labels such as today. For a recurrence, show its qualifying alert date and the older original report date. For an old handed-over incident, show its old alert date and the verified handover date with evidence. Show `—` for no verified handover; never invent one. `When` or `Latest activity`, when included, is separate from these dates and shows the latest genuine source activity. Make sources explicit:

- Slack-originated item: set `Source` to `Slack` and show the exact channel in `Channel / MR`.
- Item with active GitLab work: set `Source` to `Slack + GitLab`, show the Slack channel and MR number in `Channel / MR`, and link both.
- If more than one MR matters, show every MR number and link.

Rendered client:

```markdown
| Status | Source | Channel / MR | Item | Priority | Owner | Alert date | Handover date | Latest activity | Link |
|---|---|---|---|---|---|---|---|---|---|
| Pending | Slack | #bug-report | INTAKE-269 duplicate leads | P3 | @oncall-intake | 2026-12-14 | — | 2026-12-14 | [Slack thread](https://...) |
| In progress | Slack + GitLab | #intake-alerts · !12345 | INTAKE-270 intake transfer fix | P1 | Daiego | 2026-12-08 | 2026-12-14 | 2026-12-14 | [Handover](https://...) · [!12345](https://...) |
```

Plain terminal (wrap long text onto following rows):

```text
+--------------+-----------------------------+--------------+----------------+---------------------------+
| Status       | Item                        | Alert date   | Handover date  | Source                    |
+--------------+-----------------------------+--------------+----------------+---------------------------+
| Pending      | INTAKE-269 duplicate leads  | 2026-12-14   | —              | Slack #bug-report         |
+--------------+-----------------------------+--------------+----------------+---------------------------+
| In progress  | INTAKE-270 transfer fix     | 2026-12-08   | 2026-12-14     | Slack + GitLab !12345     |
+--------------+-----------------------------+--------------+----------------+---------------------------+
Print each incident, handover, and MR URL on a continuation line below its row.
```

Keep `Item` short (ticket id plus a few words); the full one-line summary stays in the file.
If nothing is open, state `No verified open oncall-intake items in this window` with the
coverage cutoff. If coverage is partial, say `Partial coverage; no verified current-window
open items found in checked sources`. Never report no incidents from an incomplete scan.
Do not create a fake `Pending` incident row for an empty result or a coverage gap.

## Rollover checklist and examples

Before presenting, check the local week boundaries, both eligibility gates, historical
links, deduplication, coverage limits, and the pending-first priority/activity ordering.
The following cases assume verified functional Intake scope:

- An unresolved incident from last week has no new activity. Keep its unchecked line,
  status, and source links in last week's history. Exclude it from this week's Open.
- An old incident receives an ordinary customer reply or an ETA request to its original owner on Monday. Keep it historical unless that message explicitly hands responsibility to Daiego/current on-call. A current-week reply alone is insufficient.
- A new recurrence alert fires on Monday for an older defect. Include one current-week row, show both the new alert date and original report date, and link the recurrence.
- An older incident is explicitly handed over to the current rotation on Monday. Include one row with the old alert date, Monday handover date, sender/recipient and source. A handover at next Monday's 00:00 belongs to the next week.
- A source's access time or metadata changes, but its incident activity does not. Record
  the check time if useful. Keep the incident historical; a stale open MR is insufficient.
- Daiego explicitly takes ownership of a named older incident this week. Verify Intake scope and remaining work, then record it as a dated user handover with evidence. Do not infer this from a blanket request to coordinate a previously displayed list. Preserve its real source activity date separately.
- A new week starts while a channel or older-thread reply scan is unavailable. Roll over
  anyway, reset coverage, and state the gap. Keep unverified historical items out of Open.
  Report partial coverage, even when no current items have been verified.
- A user requests last week's dates. Present that explicit window and retain its history.
  The next default request still uses the current local ISO week.

## Rules

- Never store secrets, tokens, customer personal data, or full message bodies — a one-line
  summary and a link, same as [[brain]].
- Inventory is read-only toward external services. Execution additionally permits the
  incident owner to coordinate with the selected bot only in its dedicated private thread and
  maintain the matching Linear progress status under the standing authorization above.
  Public posts, customer contact, coworker assignments, and other external writes remain
  unauthorized. The parent writes the shared on-call note; this workflow never changes
  the dashboard's `pings.json` or launchd job. A suggested human owner is a local
  suggestion, not an external assignment.
