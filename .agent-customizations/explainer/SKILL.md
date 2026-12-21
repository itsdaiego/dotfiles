---
name: explainer
description: Explain the implementation of an MR, PR, branch, or code path visually. Draw an interactive code map (a layered graph of the critical path beside a themed code editor with a one-line note per important line), then give a short written answer. Use when the user runs /explainer, asks how a change works, or asks a code question such as "where does X get set" or "why does this happen". For an MR or branch, the map shows the diff, with its tests. For a question about existing code, it shows the source. Opens a read-only worktree when the code is on another ref. Use read-mr for a short change digest, read-issue for a ticket or thread, and code-story for a guided tour of a whole feature or architecture.
---

# Explainer

Explain what the implementation does, and let the reader see it. Every explanation produces two things:

1. **A code map:** one interactive HTML page. On the left, a graph shows the code that matters, arranged by layer (UI, API, worker, domain, schema, tests), with arrows for calls and data flow and the critical path highlighted. Next to it, a read-only editor uses the user's Macmarchy theme and has a theme picker. **Swap** moves the editor to either side. Clicking a box opens its file at the right lines, and each important line carries a one-sentence note on what it does. Under the graph, an explanation panel shows a few paragraphs about the selected step, with `L123` links that jump the editor to the lines it talks about.
2. **A short written answer** in chat: what the code does, the link to the map, and the critical pieces with citations.

The map does most of the explaining, so keep the chat answer short. The spec format, renderer commands, and page features are in [references/code-map.md](references/code-map.md). Read that file before you write a spec.

## Pick the mode

- **Diff mode** applies when the user points at an MR, PR, branch, or commit. The map shows what changed: changed files open as a diff, and unchanged callers open as source for context. Focus on the critical path through the change. Add a `Tests` layer with the tests that lock the new behavior, and link each test to the code it checks with a dashed `asserts` edge. If the change has no test for a behavior it changes, say so in the chat answer. For a stacked branch, diff against its own base, not against the default branch, so earlier stacked work stays out.
- **Source mode** applies to a question about how existing code works, such as "where does X get set" or "why does this happen". The map shows the files at one commit. Keep it focused on the chain that answers the question. A broad "how does this whole feature work" tour belongs to `code-story`.

## Rules

1. Get every line number from a fresh read (`grep -n`, `git grep -n`, Read, `sed -n 'A,Bp'`) at the exact commit, never from memory, an earlier turn, or graph output.
2. Trace the full chain: from the entry point a user or system triggers, to where the value is used or leaves the process (a response, a DB write, a queue message, a network call). If a value comes from an env var, secret, config, or DB row, show that node.
3. Stay on the question. Add a guard, cache, retry, or fallback only when it changes the answer.
4. Tag claims in the chat answer: **Verified** (you ran a command, read a passing test, or hit an endpoint), **From code** (read only), or **Inferred** (neither, and say what would confirm it).
5. Never print a secret's value. Name the variable, key, or path that holds it.
6. Read only. Never run anything that writes, deletes, deploys, or spends money.

## Worktree for the code

The user wants to open the code you explain. Read it from a checkout the user can open, not from `git show` output alone.

Add a worktree when the code is on a ref the current checkout does not have: an MR or PR branch, another branch, a tag, or a commit. Skip it when the current checkout already holds the code at the right state, or when the question is about the current working tree.

1. Resolve the ref to an exact commit: `git fetch origin <branch>`, then `git rev-parse --short origin/<branch>`. For an MR, take the source branch, head SHA, and diff base from the MR (`glab api projects/<project>/merge_requests/<iid>`, using `diff_refs.base_sha` and `diff_refs.head_sha`).
2. Reuse a worktree that is already at that commit (`git worktree list`). Otherwise create a detached one, so no branch is checked out twice and nothing can be pushed from it by accident:

   ```bash
   git worktree add --detach /tmp/worktrees/<repository>/explain-<slug>-<shortsha> <sha>
   ```

   `<slug>` is the MR number (`mr-23059`) or a short branch name.
3. Read every file and take every line number from that worktree. Set the spec's `repo` to the worktree path.
4. Treat the worktree as read-only. Do not edit, commit, or push in it.
5. Leave it in place for the reader, and give the removal command (`git worktree remove <path>`). A forced removal needs the user's confirmation.

If the fetch or the worktree command fails, say so. Then point `repo` at a checkout that has both commits (diff mode reads through `git show` and `git diff`, so the commits only need to exist in that repository) and note that no worktree exists.

## Find the code

Use the fastest map available, then confirm each step by reading the source.

1. **An existing graphify graph.** For Butler code, the "Known graphs" table in the `mr-risk` skill lists each graph, its path prefix, and its coverage. Other repositories may have `graphify-out/graph.json` at their root. Set `G` to the graph's `graph.json`, then run:
   - `graphify explain "<symbol>" --graph "$G"` to list a node's callers (`<--`) and callees (`-->`).
   - `graphify path "<from>" "<to>" --graph "$G"` to find the shortest chain between two symbols.
   - `graphify query "<question>" --seed "<symbol>" --graph "$G" --budget 1500` to walk outward from a known symbol. Always pass `--seed`.
   - An ambiguous name exits with code 3 and lists the matches. Retry as `path::symbol` or the full node ID.
   - If the pyenv shim cannot find `graphify`, run `pyenv whence graphify` and set `PYENV_VERSION` to one of the versions it lists.

   Graph paths are relative to the graph's prefix. Graph line numbers trail the commit in its `BUILT_FROM` file, and the extractor misses dynamic dispatch (registries, `getattr`, string task names). Never cite a graph line. When the graph disagrees with the code, the code wins, and you say the graph is stale. Do not build or rebuild a graph during an explanation, and never write `graphify-out/` into the repository you are explaining.
2. **No graph: build the map yourself.** Run `code_map.py scan <repo> --under <subdir>` for a file-level import graph. It resolves Python imports and relative JS/TS imports. Then read the code:
   - `git grep -n -e <name> -e <CONSTANT> -e <kebab-name>` across snake_case, CamelCase, CONSTANT_CASE, kebab-case, and the HTTP header form.
   - Read about 20 lines around each hit, and classify it as a definition, caller, guard, consumer, or test.
   - Walk callers up to a real entry point (route, task, CLI, UI event), and walk down to where the value takes effect.
   - Find the tests: `git grep -n <name> -- '*test*'`.
   - When history explains the shape, use `git log -S '<identifier>' --format='%h %ad %s' --date=short | tail -1` for the commit that introduced a name.
3. For an MR, read the full diff first (`git diff <base> <head> --stat`, then each file), so no changed file is missed. Every changed file that affects behavior belongs on the map, as a node or as a note inside one.

## Build the map

1. Write `/tmp/code-maps/<repository>-<slug>/spec.json` following [references/code-map.md](references/code-map.md). Use 5–12 nodes, layers in the order data moves, labeled edges, the critical path in execution order, a `detail` of 2–4 short paragraphs for every node on the path (with `L123` links to the lines it discusses), and a one-line note on every line a reader must understand.
   - Show changed data types, enums, and validation as nodes in a `Schema` or `Types` layer. Show migrations, tables, and columns in a `Data` or `Schema` layer, and note who writes and who reads each one, and whether existing rows need a backfill.
   - In diff mode, put a note on each changed line that matters. Use `"side": "old"` for a deleted line that explains the change.
2. Run `python3 <skill dir>/scripts/code_map.py check <spec> --show-notes`. Fix every error. Read every preview line, and move or rewrite each note or `L123` detail link that does not describe the source line beside it.
3. Render the page with `python3 <skill dir>/scripts/code_map.py render <spec> --out /tmp/code-maps/<repository>-<slug>/index.html --open`. On a machine without `open`, give the path.
4. If a browser tool is available, load the page once and check it: no console errors, readable boxes, and clicking a step opens the right lines.

## Chat answer

Keep it short. The map carries the detail.

1. **Summary** in two to four sentences: what this enables or how the code works, who or what triggers it, and what is out of scope. For an MR, separate this change from behavior inherited from the target branch.
2. **Map**: the absolute path of `index.html`, the mode, the repository and exact commit (or base..head), and the worktree path if you created one.
3. **Critical pieces**: one numbered line per critical-path step, with a clickable absolute `path:start-end` citation and what the step does. Show a short source excerpt only for the one or two pieces that decide the answer. Put the repository-relative `path:start-end` above each excerpt.
4. For an MR: **Data and database changes** in one line each ("No database changes" when there are none), and **Tests**: which tests lock the behavior and any behavior without a test.
5. **Unclear**, only for real gaps, such as dynamic dispatch you could not resolve.

Use short, plain, active-voice sentences. Define project terms the first time you use them. Keep identifiers, paths, and commands exact.
