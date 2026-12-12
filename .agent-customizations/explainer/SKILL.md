---
name: explainer
description: Explain the implementation of an MR, PR, branch, or code path from source. Use when the user runs /explainer, asks how a change works, or asks a code question such as "where does X get set" or "why does this happen". Start with a short summary, then explain data types, database changes, and critical code in logical order. Cite exact source lines and open a worktree when the code is on another ref. Use read-mr for a short change digest, read-issue for a ticket or thread, and code-story for a guided tour of an existing feature or architecture.
---

# Explainer

Explain what the implementation does and where the reader can see it. For an MR or branch, cover the change itself, not the cumulative diff from earlier stacked branches. Use four sections in order: short summary, data type changes, database changes, and critical code pieces in logical execution order. For a narrow code question, skip sections with no relevant change. Every code claim cites a source line the user can open.

## Rules

1. Get every line number from a fresh read (`grep -n`, `git grep -n`, Read, `sed -n 'A,Bp'`) — never from memory or an earlier turn.
2. Link every code claim to an absolute worktree path with `:line` or `:start-end`. Can't cite it? Label it **Inferred** and say what would confirm it.
3. Show a short source excerpt for each critical piece. Put its repository-relative `path:line` location above the excerpt and mark a cut with `…`.
4. Trace the full chain: from the entry point a user or system triggers, to where the value is used or leaves the process (a header on the wire, a DB write, a network call). If it comes from an env var, secret, config, or DB row, say where and how.
5. Tag each claim: **Verified** (ran a command, read a test, hit an endpoint), **From code** (read-only), or **Inferred** (neither).
6. Stay on the question. Cover nearby behavior — a guard, cache, retry, fallback — only when it changes the answer.
7. Never print a secret's value. Name the variable, key, or path that holds it, not the contents.

## Worktree for the code

The user wants to open the code you explain. Read it from a checkout the user can open, not from `git show` output alone.

Add a worktree when the code is on a ref that the current checkout does not have: an MR or PR branch, another branch, a tag, or a commit. Skip it when the current checkout already holds the code at the right state, or when the question is about the current working tree.

1. Resolve the ref to an exact commit: `git fetch origin <branch>`, then `git rev-parse --short origin/<branch>`. For an MR, take the source branch and head SHA from the MR (`glab api projects/<project>/merge_requests/<iid>`).
2. Reuse a worktree that is already at that commit: `git worktree list`. Otherwise create a detached one, so no branch is checked out twice and nothing can be pushed from it by accident:

   ```bash
   git worktree add --detach /tmp/worktrees/<repository>/explain-<slug>-<shortsha> <sha>
   ```

   `<slug>` is the MR number (`mr-23059`) or a short branch name. Keep every temporary worktree under `/tmp/worktrees/<repository>/`.
3. Read every file and take every line number from that worktree (`git -C <worktree> grep -n`, Read). Link to absolute paths in that worktree so the reader can open them.
4. Treat it as read-only. Do not edit, commit, or push in it. Do not run anything that writes.
5. Put the worktree in the answer: its absolute path, the branch or MR, and the full head SHA. Link files with absolute paths and line numbers.
6. Leave the read-only worktree in place for the reader. If relevant, give the removal command (`git worktree remove <path>`). A forced removal needs the user's confirmation.

If the fetch or the worktree command fails, say so, read the code with `git show <ref>:<path>` instead, and note that no worktree exists.

## Research

1. `git grep -n -e <name> -e <CONSTANT> -e <header-name>` across snake_case, CONSTANT_CASE, kebab-case, and the HTTP header form.
2. Read ~20 lines around each hit to classify it: definition, caller, guard, or test.
3. Walk callers up to a real entry point and down to where the value is used. For Butler code a graph covers, use the graph first (below), then confirm each step with a fresh read.
4. Find locking tests: `git grep -n <name> -- '*test*'`.
5. Find its origin: `git log -S '<identifier>' --format='%h %ad %an %s' --date=short | tail -1` for the introducing commit; `git log -L start,end:path` for how a range changed.
6. Verify read-only at runtime when safe — a local request, a log line, a config check. Never run anything that writes, deletes, or spends money.

## Code graph

A graphify code graph maps which functions, classes, and modules call, import, or reference each other. The graph list, with path prefixes and coverage, is the "Known graphs" table in the `mr-risk` skill. Use one when the question is about Butler code inside its coverage (leads, lead chase, voice AI, phone systems, MCP plugins).

Graph paths are relative to the graph's prefix — add the prefix for the repo path. Set `G` to the graph's `graph.json`:

- `graphify explain "<symbol>" --graph "$G"` — a node's callers (`<--`) and callees (`-->`), with their files.
- `graphify path "<from>" "<to>" --graph "$G"` — shortest chain between two symbols.
- `graphify query "<question>" --seed "<symbol>" --graph "$G" --budget 1500` — walks outward from a known symbol; always pass `--seed` (a keyword-only query matches unrelated nodes).
- Ambiguous name → exit code 3 with the matches; retry as `path::symbol` or the full node ID.
- For blast radius, run `mr-risk`'s script and report its production and test dependent counts.

The graph is a map, not proof: its line numbers trail the commit in its `BUILT_FROM` file, and the AST extractor misses dynamic dispatch (a method called through a registry or `getattr`), so a node with no callers there may still have callers. Never cite a graph line number — read the file and cite that. Code wins when the two disagree; say the graph is stale.

## Answer format

Use these sections in order for an MR or branch. Include the exact MR head SHA and, when applicable, the read-only worktree path under the short summary. Skip empty sections for a narrow code question, but explicitly say "No database changes" when explaining an MR without migrations or persisted schema changes.

### 1. Short summary

In two to four sentences, say what this change enables, who or what triggers it, and what remains out of scope. Cite the most important source lines. Distinguish this MR's diff from functionality inherited from its target branch.

### 2. Data type changes

Name the new or changed types, fields, enums, and validation rules. Explain what each field means and which boundary it crosses (database, service, worker, or provider). Show only the relevant declaration or validation excerpt and cite its exact lines. Say when a type is runtime-only or generated from a source type.

### 3. Database changes

Identify migrations and new tables or columns, if any. Also name existing persisted fields whose contents or save/load behavior changes. Explain who writes and reads them, and whether existing rows need backfill. Do not call a runtime DTO a database migration. If there are no persisted changes, say so and move on.

### 4. Critical code pieces

Walk the smallest complete chain in execution order: entry point, decision or guard, source of data, translation or setup, execution, and final effect. Use a short numbered step for each critical piece with a clickable file-and-line citation and a concise source excerpt. Explain how the pieces fit together, including a meaningful fallback, safety check, or test only when it changes the answer. Avoid exhaustive file lists, incidental helpers, redundant levels of detail, and history unless they explain the behavior.

Mark code claims **From code**, runtime checks **Verified**, and unsupported conclusions **Inferred** with what would confirm them. Keep this tagging lightweight. For a fenced excerpt from the current repository, put `**Source:** \`path/from/repository/root.py:START-END\`` immediately before the fence; for another checkout, use its repository-relative path and verified lines.

## Style

Use short, plain, active-voice sentences. Define project terms on first use. Keep identifiers, paths, and commands exact. Answer a simple code question briefly; spend the detail on the critical pieces when explaining an MR.
