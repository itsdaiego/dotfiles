---
name: code-story
description: Explain code visually with an interactive code map, a layered graph of the real functions with arrows and a numbered critical path, beside a themed code editor, an explanation panel for each step, and a one-line note on each important line. Use when the user runs /code-story or /explainer, or asks how an MR, PR, branch, or commit works, how a feature or component works ("walk me through X", "how does X fit together"), or a narrow code question ("where does X get set", "why does this happen"). An MR, branch, or commit gets diff mode with its tests. A question about existing code gets source mode. A stack of Butler MRs gets its risk from a background job once the views are ready; a single MR gets risk only when the prompt asks. Read-only. Do not use for a short change digest (read-mr), a ticket or thread (read-issue), or a correctness review with findings (review-mr).
---

# Code story

Explain code so a person can see it. Every answer produces two things:

1. **A code map.** This is one interactive HTML page. On the graph side, the code that matters is laid out by layer (UI, API, service, worker, domain, schema, tests). Arrows show calls and data flow, and the critical path is numbered. Under the graph, an explanation panel tells each step in a few paragraphs. Its `L123` links jump the editor to the lines the text talks about. On the code side, a read-only editor uses the user's Macmarchy theme and has a theme picker. **Swap** puts the code on either side. Each important line carries a one-sentence note.
2. **A short chat answer.** It gives the summary, the path to the map, one line per step, and the use cases or test coverage.

The map carries the detail, so keep the chat short. Read [references/code-map.md](references/code-map.md) before you write a spec. It documents the spec format, the commands, and the page.

```bash
M=<this skill dir>/scripts/code_map.py
```

## Pick the mode

Choose the mode from the request. Say which one you picked.

- **Diff** applies to an MR, PR, branch, or commit. The map shows the change: changed files open as a diff, and unchanged callers open as source for context. Follow the critical path through the change. Add a `Tests` layer with the tests that lock the new behavior, and link each test to the code it checks with a dashed `asserts` edge. Say which changed behavior has no test. For a stacked branch, diff against its own base so earlier stacked work stays out. For a large MR, map the main runtime path and fold supporting changes (generated files, fixtures, docs) into the notes or the chat answer. Do not draw a box for every file. When an MR has independent parts, such as runtime code plus a one-time script, draw each part as its own flow. Put the main one in `path`, and mark the others with dashed edges.
- **Focused** applies to a narrow question about existing code, such as "where does X get set" or "why does this happen". Use source mode, and draw only the chain that answers the question, from the entry point to where the value takes effect. Usually 4–8 nodes are enough.
- **Tour** applies to "walk me through X", or how a feature, component, worker, or pipeline works. Use source mode, and show how the layers connect: definition and wiring, then the trigger, the run, the effect, and the consumers. Add 2–4 real use cases.

## Several MRs and stacks

When the request names more than one MR, a stack, or "the MRs for X", treat it as a stack of maps: one map per MR, linked so the reader pages through them in order.

1. **Find the MRs.** For a stack, start from any MR in it: `python3 "$M" stack --project <group/repo> --mr <iid> --title "<name>" > /tmp/code-maps/<repository>-stack-<slug>/found.json`. It walks GitLab by branch: the parent is the MR whose source branch this MR targets, and children target this MR's branch. Every GitLab list call follows every page, 100 rows at a time, so a long stack or a busy branch is never cut off. Each item has its title, state, base and head SHAs, CI status, open thread count, and parent; `forks` lists MRs with more than one child. When the branches no longer chain (a merged parent can retarget its child to the default branch), pass the order yourself with `--mrs 30774,30798,30806`. To find MRs by text, author, label, or target branch, use `python3 "$M" mrs --project <group/repo> --search "<text>"` (also paginated) and pick from the result.
2. **Open the stack before the maps exist.** Write the manifest at `/tmp/code-maps/<repository>-stack-<slug>/stack-manifest.json` right away: the found JSON's `title` and `items`, each with a `spec` path such as `specs/mr-<iid>.json` (relative to the manifest). Render it with `python3 "$M" render-stack <manifest> --out-dir <folder>/out --allow-pending`, list it on the code map hub with `python3 "$M" serve <folder>/out --risk` (Butler) or without `--risk` elsewhere, and give the user the address it prints now. Every MR page starts as "map being written". The server re-renders a page as soon as its spec lands and passes the check. Open pages update their MR list and swap the new map in place without reloading the window, so the user reads the first maps while the rest are written. Add each MR's one-line `summary` to the manifest as it comes in; the next refresh picks it up. Work ready as you go: when you map several stacks at once (one per provider, team, or feature), write the bottom MR of each stack first, and tell the user each one's address as soon as it lands. Then keep writing the rest without waiting for a reply.
3. **Map each MR on its own.** Each MR is diffed against its own base, the MR below it, never against the default branch, so earlier MRs' changes stay out of its map. Use the `base` and `head` from the found item. One read-only worktree at the top MR's head usually holds every commit, because each MR's head is an ancestor of the next; for merged MRs, fetch `refs/merge-requests/<iid>/head` first. Give each spec 4–8 nodes on what this MR adds, and say in its `summary` how it builds on the MR below. Leave MR numbers and ticket IDs out of specs (a hook blocks them, and it must never be bypassed); name neighbouring MRs by what they do, because the stack bar shows the numbers.
4. **Write the maps fast.** Most of a spec writer's time is model round trips, and gathering the diff with a dozen separate git calls is the largest avoidable part. Before writing a spec, run `python3 "$M" dossier --repo <worktree> --base <base> --head <head> --out <folder>/dossiers/mr-<iid>.md`: one file with the stat, the diff, and every changed file at head with line numbers. Read it once, then write the spec. For more than three MRs, when the user has allowed subagents, give each MR to one subagent (on `pi-claude-cli/claude-opus-5-5`, in the launching harness's profile) with a brief that names its base, head, worktree, dossier, output path, place in the stack, and the rules above. Keep a rolling pool of about six: start the next MR as soon as one finishes, never in fixed batches, because a batch waits for its slowest member. Answer a subagent's question once, then add the answer to every brief that has not started.
5. **Check the stack.** When every page is ready, run `render-stack` once without `--allow-pending`: it refuses any spec that fails the check or whose base or head is not that MR's own.
6. In the chat answer, give a short table of the stack (number, MR, what it adds, state) and the served address. Explain each MR briefly; the maps carry the detail.

## MR risk

Risk never holds up a map, and building the views is the job. Risk fills in afterwards, in the background, on the pages the user already has open.

**Stacks and several MRs (Butler):** run the risk job once the views are ready. Serve the stack with `python3 "$M" serve <folder>/out --risk` and the server starts it by itself when every MR page has its map. When the stack is already served, run `python3 "$M" risk-stack <manifest> --detach` after the last map lands. Do not wait for it, and do not review the MRs yourself; the job does the work and the chips update in place. For each MR without a result, the job:

- runs the `mr-risk` skill's blast-radius script against the Butler code graph and lists changed paths that always need a person;
- asks TypeSafe Jev for an independent classification (skipped when a path already decides the result, retried once on a network failure);
- applies the `mr-risk` policy rules a script can apply (always-human path makes it high, more than 1,000 semantic lines raises one step, high reach raises one step, medium reach lifts low to medium) and the attention label (low skips review only with green CI);
- writes `"risk": {"level", "attention", "jev", "reason", "head", "source": "background job"}` into that MR's manifest item, so `risk …` turns into `risk low|medium|high|unknown` on every open page.

A failed assessment shows as `unknown · Needs review` with the reason, never as a missing chip. The log is `risk-job.log` beside the manifest (or in the served folder). Results cover the head they name; after a push, run `risk-stack <manifest> --force` again.

**One MR, or a full review:** add a risk assessment only when the prompt asks for it ("include risk", "MR risk", "how risky is this", "should I review this closely"). Then load the `mr-risk` skill and follow it completely, report the level, the Jev result or skip reason, the attention label, and one concrete reason, and add a paragraph that starts with `Risk:` to the `detail` of each node it touches. You may also replace a background result in the manifest with your own; the open page picks it up. For a repository outside Butler, the job has no graph or policy: give a short risk read from the diff (what could break, who would notice, what tests cover it) only when asked, and say that no policy applies.

## Rules

1. Get every line number from a fresh read (`grep -n`, `git grep -n`, Read, `sed -n 'A,Bp'`) at the exact commit. Never take one from memory, an earlier turn, or graph output.
2. Trace the full chain, from the entry point a user or system triggers to where the value is used or leaves the process: a response, a DB write, a queue message, or a network call. When a value comes from an env var, secret, config, or DB row, show that node.
3. Stay on the question. Add a guard, cache, retry, or fallback only when it changes the answer.
4. Tag claims in the chat answer: **Verified** (you ran something, read a passing test, or checked runtime), **From code** (read only), or **Inferred** (neither, and say what would confirm it).
5. Never print a secret's value. Name the variable, key, or path that holds it.
6. Read only. Never run anything that writes, deletes, deploys, or spends money, and never comment on, approve, or edit an MR.

## Worktree for the code

The user wants to open the code you explain. Read it from a checkout they can open, not only from `git show` output.

Add a worktree when the code is on a ref the current checkout does not have: an MR or PR branch, another branch, a tag, or a commit. Skip it when the current checkout already holds the code at the right state, or when the question is about the current working tree. If relevant files have uncommitted edits, say whether the map includes them.

1. Resolve the ref to an exact commit. For an MR, take the head SHA and the diff base from the MR (`glab api projects/<project>/merge_requests/<iid>`, using `diff_refs.head_sha` and `diff_refs.base_sha`). For a branch, `git fetch origin <branch>`, then `git rev-parse origin/<branch>`.
2. Reuse a worktree that is already at that commit (`git worktree list`). Otherwise create a detached one, so no branch is checked out twice and nothing can be pushed from it:

   ```bash
   git worktree add --detach /tmp/worktrees/<repository>/story-<slug>-<shortsha> <sha>
   ```

   `<slug>` is the MR number (`mr-23059`) or a short name.
3. Read every file and take every line number from that worktree. Set the spec's `repo` to the worktree path.
4. Treat the worktree as read-only. Leave it in place for the reader, and give the removal command (`git worktree remove <path>`). A forced removal needs the user's confirmation.

If the fetch or the worktree command fails, say so. Point `repo` at a checkout that has both commits, because diff mode reads through `git show` and `git diff`, and say that no worktree exists.

## Find the code

Use the fastest map available, then confirm every step by reading the source.

1. **An existing graphify graph.** For Butler code, the "Known graphs" table in the `mr-risk` skill lists each graph, its path prefix, and its coverage. Other repositories may have `graphify-out/graph.json` at their root. Set `G` to the graph's `graph.json`, then run:
   - `graphify explain "<symbol>" --graph "$G"` to list callers (`<--`) and callees (`-->`).
   - `graphify path "<from>" "<to>" --graph "$G"` for the shortest chain between two symbols.
   - `graphify query "<question>" --seed "<symbol>" --graph "$G" --budget 1500` to walk outward from a known symbol. Always pass `--seed`.
   - An ambiguous name exits with code 3 and lists the matches. Retry as `path::symbol` or the full node ID.
   - If the pyenv shim cannot find `graphify`, run `pyenv whence graphify`, then set `PYENV_VERSION` to one of the versions it lists.

   Graph paths are relative to the graph's prefix. Graph line numbers trail the commit in its `BUILT_FROM` file, and the extractor misses dynamic dispatch (registries, `getattr`, string task names). Never cite a graph line. When the graph disagrees with the code, the code wins, and you say the graph is stale. Never build or rebuild a graph for an explanation, and never write `graphify-out/` into the repository.
2. **No graph.** Build the map yourself. `python3 "$M" scan <repo> --under <subdir>` gives a file-level import graph for Python and relative JS/TS imports. Then:
   - `git grep -n -e <name> -e <CONSTANT> -e <kebab-name>` across snake_case, CamelCase, CONSTANT_CASE, kebab-case, and the HTTP header form.
   - Read about 20 lines around each hit, and classify it as a definition, registration, caller, guard, consumer, or test.
   - Walk callers up to a real entry point (route, task, schedule, CLI, UI event, agent tool call), and walk down to where the value takes effect.
   - Search source for dynamic dispatch, because an import graph misses it.
   - Find the tests: `git grep -n <name> -- '*test*'`.
   - When history explains the shape, `git log -S '<identifier>' --format='%h %ad %s' --date=short | tail -1` finds the commit that introduced a name.
3. **For an MR:** read the description, then the full diff (`git diff --stat <base> <head>`, then each file that matters), so no behavior change is missed. Every changed file that affects behavior belongs on the map, as a node or as a note inside one. Also read the repository's `AGENTS.md` for each directory you explain.

## Build the map

1. Write `/tmp/code-maps/<repository>-<slug>/spec.json` following [references/code-map.md](references/code-map.md):
   - Use 5–12 nodes, with layers in the order data moves. Show changed types, enums, and validation in a `Schema` or `Types` layer. Show migrations, tables, and columns in a `Data` layer, with notes on who writes and who reads each one and whether existing rows need a backfill.
   - Label every edge with what crosses it (`JSON`, `user_id`, `enqueue`, `upsert`, `props`).
   - Give each node on the path a `detail` of 2–4 short paragraphs: what it does in this flow, what it receives and from where, what it hands to the next step, and what a reader would miss. In diff mode, also say what changed, why, and what could break. Link every line you discuss with `L123`.
   - Add a one-line note on each line a reader must understand: guards, branches, writes, outbound calls, defaults, and the changed lines that matter. Use `"side": "old"` for a deleted line that explains a change.
2. Humanize the map text. Load the `humanizer` skill and apply it in embedded mode to every piece of prose in the spec: `title`, `question`, `summary`, each node's `summary` and `detail`, each file's `summary`, every note, and every edge label. Remove its tells, such as "not X but Y" or "instead of" contrasts, fragment openers and closers ("New helper.", "Unchanged."), metaphors, forced triads, and dashes used as connectors. Leave code, identifiers, paths, numbers, and `L123` links exactly as they are. Do not add a fact the code does not support.
3. Run `python3 "$M" check <spec> --show-notes`. Fix every error. Read every preview line, and move or rewrite each note or `L123` link that does not describe the source line beside it.
4. Run `python3 "$M" render <spec> --out /tmp/code-maps/<repository>-<slug>/index.html`.
5. List it on the machine's code map hub with `python3 "$M" serve /tmp/code-maps/<repository>-<slug>/index.html --feature "<feature>" --link <MR or PR URL>`, so the user can chat with Pi about any selection, jump to definitions, and open any file in the repository. The command returns at once: it registers the map and starts the hub on port 7770 when it is not running yet. Every map keeps the address `http://127.0.0.1:7770/m/<folder>/`, and `http://127.0.0.1:7770/` lists every map on the machine, so never start a second server on another port. `--feature` names the group the home page lists the map under: the feature, product area, or ticket topic the map explains, reused from earlier maps of the same feature when one exists. Without it, the map is grouped under its repository. Give `--link` for the MR or PR in diff mode, and repeat it for related links. The hub keeps a copy of every map in `~/.local/share/code-maps`, so the list survives the cleanup of `/tmp`. If `serve` reports that port 7770 is taken by another program, tell the user which program holds it and stop; do not pick another port on your own. Without a `--profile`, the map's chats use the profile of the harness that runs the command, so work maps get work Pi and personal maps get personal Pi. Chats always run on `pi-claude-cli/claude-opus-5-5`. Give the user the address it prints. In a Pi Pocket session, also publish the page with the `artifact` tool (`path` set to the rendered file), so Ask Pi works from Pocket's viewer.
6. If a browser tool is available, load the page once. Check that there are no console errors, that the boxes are readable, and that the first step opens on the right lines.

## Chat answer

- **Summary**, in two to four sentences: what this does or enables, what triggers it, and where it ends. For an MR, keep this change separate from behavior inherited from the target branch.
- **Map**: the map's hub address (and the absolute path of `index.html`), plus `http://127.0.0.1:7770/` for every earlier map, the mode, the repository and exact commit (or base..head), and the worktree path if you made one. Mention once that selecting text and pressing ⌘I asks Pi, that ⌘-click goes to a definition, and that ⌘K opens any file.
- **Steps**: one line per numbered step, with a clickable absolute `path:start-end` citation. Show a short real source excerpt only for the one or two steps that decide the answer. Put the repository-relative `path:start-end` above it, and never stitch lines together with `...`.
- **Tour mode:** **How it is used**, with 2–4 use cases. For each, give the trigger and its cited call site, the steps it passes through, and the result. Do not invent a use case. If there is one caller, say so.
- **Diff mode:** **Data and database changes**, one line each ("No database changes" when there are none). **Tests**: what locks the behavior and what has no test. For a Butler MR with model-facing changes (prompts, tool descriptions, agent instructions), say whether the description has eval evidence for the current head.
- **Risk**, only when asked. See "MR risk (opt-in)".
- **Knobs and edges**, only for settings, toggles, limits, retries, or failure modes that change behavior. **Unclear**, only for real gaps.

When the user asks for a per-file list, such as one line for each changed file, read every file's diff before you write it. Give each file one plain sentence about what it does in this change, group the files by area, and mark generated files, data files, and call-site-only updates as such.

Before you answer, confirm the commit has not moved. Apply the `humanizer` skill in embedded mode to all chat prose, including per-file lists and step lines, and leave code, paths, and identifiers untouched. Use short, plain, active-voice sentences. Define a project term the first time it matters. Keep identifiers, paths, and commands exact.
