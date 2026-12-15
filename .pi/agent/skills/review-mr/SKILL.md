---
name: review-mr
description: Use when reviewing a GitLab merge request — fetches MR diff via glab, inspects for correctness/bugs/quality, checks codebase standards, and writes review to ~/Code/.claude/code-reviews/. When Daiego asks for the review, it acts on in-scope Intake MRs from Alvin, Shiva, or Urvas — approves clean ones and posts confirmed blocking findings with write-mr-comment. Everything else stays a local report.
---

# Review MR

Review a GitLab merge request for correctness, bugs, code quality, and adherence to codebase standards.

## Proactive mode (scope and authorization)

The skill acts on GitLab (approves or posts blocking comments) only when **all** of these hold. Otherwise it writes the local review file and reports, and nothing goes to GitLab.

1. **Daiego asked for this review in the current conversation.** A direct request ("review these MRs", "review today's intake MRs") counts. A schedule, `start-reviewer`, `walle-review`, an autonomous loop, or another agent's verdict never counts.
2. **The MR is in scope:** it is Intake work (shared in `#intake-internal`, an `INTAKE-` ticket, or intake code paths) **and** a human on this list authored it:
   - Alvin Wang (`acwang`)
   - Shiva (`shiva.eve`)
   - Urvas (resolve the GitLab username with `glab api users?search=urvas` and confirm it before acting)
   Do not review other people's MRs. When a request includes one, skip it and say so.
3. **Daiego has not reviewed it yet.** Skip it when he already approved, commented, or left a discussion on it, and report it as already reviewed.
4. **It is not our own or agent-created.** Never approve an MR that Daiego authored or that a bot account created (for example `devin-service-account`), even when an in-scope person posted it. Review it, post blocking findings, and report it as "ready for your approval" instead.

When the four conditions hold, act on the verdict:

| Verdict | GitLab action |
| --- | --- |
| `Approve` or `Approve with nits` | Approve the exact reviewed head (see "Approving"). Do not post the nits or suggestions. |
| `Request changes` | Post each confirmed high-severity finding live as an inline discussion, written with the `write-mr-comment` skill. Do not approve. |
| Review could not finish (no exact head, missing diff, unclear intent) | No GitLab action. Report what blocked it. |

## Publishing review comments

Publish only verified critical or blocking findings (see Approval rule). Write each one with the `write-mr-comment` skill. Keep suggestions and nits in the local review file. Post a suggestion or nit only when Daiego explicitly asks to publish that specific finding after seeing it.

## Approving

Approve only through proactive mode or when Daiego names that specific MR in the current conversation.

1. Re-read the MR right before approving: `glab api projects/:id/merge_requests/<IID>`. Stop when `sha` differs from the head you reviewed, the pipeline failed, `has_conflicts` is true, or the MR is a draft, closed, or merged.
2. Approve that exact head: `glab mr approve <IID> --sha <reviewed_head_sha>`.
3. Record the approval (head SHA and time) in the review file.

## Inputs

The user provides one of:
- An MR number (e.g. `!12345` or `12345`)
- An MR URL (e.g. `https://gitlab.com/group/repo/-/merge_requests/12345`)
- A branch name to look up

If no MR is specified, ask for one.

## Workflow

### 1. Fetch MR metadata and diff

```bash
# Get MR details
glab mr view <MR_NUMBER>

# Get the full diff
glab mr diff <MR_NUMBER>

# Get diff refs (needed for draft comments later)
glab api projects/:id/merge_requests/<MR_NUMBER> | python3 -c "import sys,json; d=json.load(sys.stdin); print(json.dumps(d.get('diff_refs')))"
```

Extract: title, description, source branch, target branch, author, changed files list, and **diff_refs** (base_sha, head_sha, start_sha).

### 1a. Generate review attention

For every MR, invoke the `mr-risk` skill after you fetch its metadata and refs. Use the exact-head diff, changed paths, checks, tests, pipeline, merge state, and discussion. The skill applies deterministic policy first, skips Jev for unavoidable high results, and otherwise uses Jev as an independent low-versus-medium signal before producing the final risk and attention label.

This result is private review metadata for Daiego. Do not add it to the MR description, post it to GitLab, or let it change the approval verdict. Record the final risk, the TypeSafe Jev result, skip reason, or availability error, the evidence, and any disagreement or uncertainty in the local review file. Missing evidence cannot justify `Don't need review`.

### 2. Understand the change

- Read the MR description and any linked issues for context.
- Identify the category: feature, bugfix, refactor, migration, config change, etc.
- If the intent is unclear from the description and diff, **ask clarifying questions** before proceeding with the review.
- **Check the description against the final diff.** Flag it as a non-blocking finding when it describes an abandoned plan, lists commits, routes, DTOs, files or behavior the diff does not contain, or omits a significant change the diff does contain. Also compare it to the commit messages, which usually reflect the latest approach. The description often doubles as the rollout doc, so a stale one misleads reviewers and deployers. Name the specific stale claims and state what the code actually does. A title or description fix never blocks approval: recommend approving the code and ask for the edit in a `suggestion` comment.

### 2a. Check model-facing eval evidence

When the diff changes tool descriptions, agent instructions, prompts, or model decisions, check the MR description, commits, and discussions for eval results on the current behavior. Identify the affected behavior and record one status: **evaluated** (results, command, and evidence), **explicitly deferred** (decision, reason, and alternative validation), or **pending** (what remains). A draft result or open bot thread is not a completed eval. Check whether later code changes invalidate earlier evidence. Report missing or stale evidence and unresolved eval threads as non-blocking suggestions unless they reveal a separately confirmed high-severity defect or failed required check. Do not resolve threads or claim that an eval passed without verifying its results.

### Approval rule

The verdict drives the GitLab action only in proactive mode (see above). Outside it, the verdict is a recommendation to Daiego.

Recommend approval unless the review found a confirmed **high-severity** problem. Only these block approval:

- A bug that breaks behavior, loses or corrupts data, or opens a security, authorization, or tenant-isolation hole.
- A gate leak (step 3a).
- An unsafe migration or rollout: a broken migration chain, an irreversible destructive change, or a deploy-order trap.
- A failed required CI check, merge conflicts, or a review that could not inspect the exact head.

These never block approval. Recommend approval, and leave them as non-blocking comments only when they are worth raising:

- A title or description that needs a fix, including stale claims, a wrong commit list, or outdated eval or CI notes.
- Findings of medium or low severity: suggestions, coverage gaps, nits, cleanups, and open bot threads about them.
- A medium or high mr-risk tier, or a `Needs review` or `Should review` attention label, on its own.

Use `Approve with nits` when such non-blocking items exist.

### 3. Review the diff — file by file

For each changed file, read the full current version (not just the diff) to understand context:

**Correctness & Bugs:**
- Logic errors, off-by-one, race conditions, null/None handling
- Missing error handling at system boundaries (external APIs, user input)
- Incorrect assumptions about data shape or state
- Edge cases not covered
- Database query correctness (N+1, missing indexes for new queries, transaction safety)
- Security issues (injection, auth bypass, data exposure)

**Code Quality:**
- Code duplication — is similar logic already implemented elsewhere?
- Naming clarity — do variables/functions/classes communicate intent?
- Function size — should anything be extracted?
- Unnecessary complexity — simpler way to achieve the same result?
- Dead code or unused imports introduced

**Standards & Practices (check AGENTS.md / CLAUDE.md in the repo):**
- Type safety — no `Any`, no `# type: ignore`, proper type hints
- Import style — top-level imports, `dict` not `typing.Dict`
- API conventions — snake_case URLs, proper DB session scoping, RLS usage
- Pydantic models — correct base class (`BaseAPIModel` vs `BaseBackendModel`)
- Test coverage — are new code paths tested? Are snapshot tests updated?
- Codegen — if DTOs changed, was codegen run?

**Reuse Opportunities:**
- Search the codebase for existing utilities, helpers, or patterns that could replace new code.
- Check if the change duplicates logic from another module.
- Suggest augmenting existing abstractions rather than creating parallel ones.

### 4. Write the review

Create a review file at:
```
~/Code/.claude/code-reviews/MR-<number>-review.md
```

Use this structure:

```markdown
# MR !<number>: <title>

**Author:** <author>
**Branch:** <source> -> <target>
**Reviewed:** <date>

## Summary

<1-2 sentence summary of what the MR does and your overall assessment>

## Review risk (private)

<Final low / medium / high risk, TypeSafe Jev result, skip reason, or availability error, policy version, matched rules, exact head, blast radius, and uncertainty.>

## Review attention

<Needs review / Should review / Don't need review, with one short reason.>

## Verdict

<ONE OF: Approve / Approve with nits / Request changes. Request changes only for a high-severity issue (see Approval rule).>

## GitLab action

<Approved at <sha> / Posted N blocking discussions (links) / None, with the reason (out of scope, already reviewed, agent-created, not requested by Daiego, head changed).>

## Model-facing evals (when applicable)

<Evaluated, explicitly deferred, or pending. Name the affected behavior, current-head evidence or alternative validation, and any unresolved discussion. Label draft results as drafts.>

## Critical Issues

<High-severity issues that must be fixed before merge (see Approval rule). A description fix or a medium/low finding goes under Suggestions. Empty section = none found.>

### <filename>:<line range> — <short title>
<description of the issue, why it matters, and suggested fix>

## Suggestions

<Non-blocking improvements — better patterns, readability, reuse opportunities.>

### <filename>:<line range> — <short title>
<description and suggestion>

## Nits

<Minor style/naming/formatting observations. Optional.>

## Questions

<Anything unclear about intent or design decisions that should be answered before merge.>
```

### 5. Present findings

After writing the file, give a concise summary to the user:
- Overall verdict and the GitLab action taken (approved, posted comments with links, or none and why)
- Review attention and its reason
- Count of critical issues / suggestions / nits
- The top 1-3 most important findings
- Path to the full review file

Outside proactive mode, do not offer to post the review to GitLab. Only do so if the user explicitly asks.

## Comment Style

When writing review comments (both in the review file and as draft notes on the MR), be **simple and direct**. State what's wrong and what to do instead. No labels, no preamble.

Good:
- `Use datetime.now(timezone.utc) for a timezone-aware datetime instead of naive datetime.now().`
- `` `region` isn't passed here so it defaults to US. Non-US tenants will hit the wrong SOAP endpoint. Wire the region from `Five9TelephonyConfig` through to the constructor. ``
- `This swallows the exception and returns 200 for a single-event POST. If processing fails, the event is lost with no retry. Re-raise so the caller sees a 500 and can retry.`

Bad:
- `**Suggestion: datetime.now() produces naive datetime** \n\n datetime.now() without a timezone produces a naive datetime, which can cause issues downstream when compared with timezone-aware datetimes. Use datetime.now(timezone.utc) for consistency (timezone is already imported in this file).`
- `**Critical Issue: Webhook has NO authentication** \n\n Every other webhook in the codebase has authentication: ...`

## Posting Comments to GitLab

Create each comment as a draft note via the GitLab API (pattern below). Drafts are only visible to the reviewer until published. In proactive mode, publish the blocking drafts right away:

```bash
glab api projects/:id/merge_requests/<MR_IID>/draft_notes/bulk_publish --method POST
```

When Daiego asked for drafts only, leave them unpublished.

### Critical: Creating Draft Notes Correctly

Draft notes **MUST** be created with full position data in a single POST. **Never update a draft note's text via PUT** — this wipes the position fields and breaks GitLab's diff viewer (files become unclickable/uncollapsible).

Use this Python script pattern to create draft notes:

```python
import json, subprocess, tempfile, os, hashlib

DIFF_REFS = {
    "base_sha": "<from glab api>",
    "start_sha": "<from glab api>",
    "head_sha": "<from glab api>",
}

def line_code(path, old_line, new_line):
    """Compute GitLab's line_code identifier for a diff position."""
    path_sha = hashlib.sha1(path.encode()).hexdigest()
    return f"{path_sha}_{old_line}_{new_line}"

def make_position(path, new_line, old_line=None):
    """Build a complete position object with line_range (required for rendering)."""
    old_l = old_line or 0
    lc = line_code(path, old_l, new_line)
    return {
        **DIFF_REFS,
        "position_type": "text",
        "new_path": path,
        "old_path": path,
        "old_line": old_line,
        "new_line": new_line,
        "line_range": {
            "start": {"line_code": lc, "type": "new", "old_line": old_line, "new_line": new_line},
            "end":   {"line_code": lc, "type": "new", "old_line": old_line, "new_line": new_line},
        }
    }

def create_draft_note(note_text, file_path, new_line, old_line=None):
    """Create a single draft note with correct position data."""
    payload = {
        "note": note_text,
        "position": make_position(file_path, new_line, old_line),
    }
    with tempfile.NamedTemporaryFile(mode='w', suffix='.json', delete=False) as f:
        json.dump(payload, f)
        tmpfile = f.name

    result = subprocess.run(
        ["glab", "api", "projects/:id/merge_requests/<MR_IID>/draft_notes",
         "--method", "POST", "--input", tmpfile, "-H", "Content-Type: application/json"],
        capture_output=True, text=True, cwd="<repo_root>"
    )
    os.unlink(tmpfile)
    return result
```

### Key Rules

1. **Always use `--input <file> -H "Content-Type: application/json"`** with `glab api`. Other approaches (`--raw-field`, `-F`) do not properly serialize nested `position` objects.
2. **Always include `line_range`** in the position. Without it, GitLab's diff viewer can break.
3. **Compute `line_code`** as `sha1(file_path)_{old_line}_{new_line}`. For new files, `old_line` is 0.
4. **Never PUT to update draft note text.** If you need to change a note, DELETE it and POST a new one.
5. **`new_line`** refers to the line number in the new version of the file (right side of the diff). For new files, this is the line number in the file. For modified files, use the line number from the `@@` hunk header's `+<start>,<count>` side.
6. **Get diff_refs** from the MR metadata (`glab api projects/:id/merge_requests/<MR_IID>` → `.diff_refs`), not hardcoded.

## Parallel Agent Strategy

When the MR touches multiple independent areas (e.g. backend + frontend, or multiple services), dispatch parallel Explore agents to examine codebase standards and find reuse opportunities in each area. Use worktree isolation for any agents that need to check out different branches.

## Red Flags to Always Call Out

- `# type: ignore` or `Any` usage (per CLAUDE.md rules)
- Force pushes or `--no-verify` in scripts
- Missing DB migrations for model changes
- API endpoints mixing global and non-global roles
- Unscoped DB sessions (should use RLS)
- Secrets or credentials in code
- Missing codegen after DTO changes
- Stale MR description that no longer matches the final diff (non-blocking: ask for the edit, still approve)
