---
name: review-story
description: Guide someone through one GitLab MR or GitHub PR as a story, putting its existing diff in the logical order a reviewer should read it. Use when asked for a narrative diff, guided code review, review walkthrough, or an explanation of how the pieces of one change fit together. Read-only; do not use for stacked MRs, a short change digest (read-mr), or a correctness review with findings (review-mr).
---

# Review story

Build a reading path through **one existing change**. Do not reorder files in GitLab, split the MR, or imply that a logical reading order is the order in which the author wrote the code. The result is a guide to the diff, not an approval recommendation.

## Workflow

1. Identify the MR or PR from the URL, number plus repository, branch, or conversation. If several fit, ask which one. Fetch the title, description, source and target refs, exact head SHA, merge base, changed paths, commits, and full diff. For GitLab, use read-only GitLab tools or `glab mr view` and `glab mr diff`; for a local branch, compare the merge base with HEAD and label the output a branch walkthrough. Never include unrelated local working-tree edits without saying so.
2. Read the affected production code and focused tests in context. Establish the problem and the observable before/after behavior from the diff. Treat the description as a claim and check it against the code. Distinguish authored code from generated files, snapshots, renames, and formatting. Do not infer intent from filenames or commit messages alone.
3. Trace the changed path from entry point through contracts or data, core logic, wiring, failure behavior, and verification, choosing only the steps that actually exist. Place each hunk where it helps a reader understand the next step. If several independent flows exist, give each its own short path. Identify dependencies between steps; do not force a chronological story when the evidence does not support one.
4. When graphify already covers the code, optionally use `graphify explain`, `graphify path`, or a seeded query to find possible callers and connections. Locate the graph through the installed `mr-risk` skill's Known graphs table (`review-risk` on older checkouts); do not duplicate graph paths here. Check graph freshness and every suggested relationship against current source. If missing, stale, or uncovered, use source search instead. Never build or rebuild a graph during this walkthrough.
5. For each step, cite the changed file and target-side line range (or old-side lines for deletions), give one or two sentences explaining what changed and why the reader sees it now, and state one specific thing to check. Include a concise source excerpt for the critical transition when it makes the path easier to follow. Verify path and line numbers against the exact head; never invent an anchor or cite graph line numbers. Link to a verified diff hunk when possible. Otherwise link to the MR's diff page and give the path and hunk header; an exact-head blob link is useful for code context but is not a diff link. For local files in Pi Pocket, use clickable absolute paths with `:line` or `:start-end` instead of `#L` anchors.
6. Account for the rest of the diff in one line (generated output, tests, or ancillary edits), and flag any significant changed area that does not fit the claimed story. Recheck the head SHA before returning; if it moved, refetch instead of presenting stale lines. Do not claim tests passed without observed results.
7. If the change is in Butler, load and run the installed `mr-risk` skill (`review-risk` on older checkouts) on the exact head, including its blast-radius script and TypeSafe Jev when required. State the risk, Jev result or skip/unavailability, blast-radius result, review-attention label, and one concrete reason separately from the story. Do not turn the walkthrough into a correctness verdict. Do not post comments, approve, edit, push, or publish anything.

## Output

Start with a 1–2 sentence explanation of the change and its purpose. Then give a numbered **Read the diff in this order** list, normally 3–6 steps. Each step contains:

- **What happens:** the behavior or contract, followed by the specific changed location and a verified link.
- **Why now:** how this step sets up or follows the previous one.
- **Check:** one concrete reviewer question about the changed behavior, boundary, or test.

End with **The rest of the diff** (briefly account for non-story files) and **What is still unclear** only when the source leaves a real gap. For Butler, include the separate review-attention result from step 7. Keep the guide short enough to navigate the real diff, not replace it. If the change is trivial, use fewer steps. If the diff has no coherent end-to-end path, say so and group related hunks without inventing one.
