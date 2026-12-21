---
name: code-story
description: Guide someone through an existing feature, component, or architecture visually. Draw an interactive code map that shows how data moves through the layers (UI, API, services, workers, schema), with arrows between the real functions, a numbered path in the order the system runs, and a themed code editor with a one-line note per important line. Then tell the story briefly in chat. Use when the user runs /code-story or asks "walk me through how X works", "tell me the story of X", "how does this worker/service/pipeline fit together", or "how is X defined and used". Read-only. Do not use for one MR or PR diff (review-story or explainer), a narrow "where does X get set" question (explainer), or a ticket or thread (read-issue).
---

# Code story

Show how **code that already exists** works at one exact commit, as a picture a person can explore. The subject is a feature, a component (a worker, service, pipeline, agent tool, or provider integration), or a slice of architecture. The result has two parts:

1. **A code map**: an interactive HTML page with a layered graph of the subject on the left and a read-only code editor on the right. It uses the user's Macmarchy theme and has a theme picker, and **Swap** puts the code on either side. The graph shows how the layers connect: UI to API, API to service, service to worker or queue, and everything to the schema it reads or writes. The numbered path follows one run from trigger to effect. Clicking a box opens the real source at its lines, and each important line carries a one-sentence note. Under the graph, an explanation panel tells that step's part of the story in a few paragraphs, with `L123` links into the code.
2. **A short story in chat** that walks the numbered path and names the concrete use cases.

It is not a design review, a refactor proposal, or a list of files.

## Renderer

The map is drawn by the `explainer` skill's renderer. The path below is relative to this skill's directory:

```bash
M=<this skill dir>/../explainer/scripts/code_map.py
```

The spec format, commands, and page features are in `../explainer/references/code-map.md`. Read it before you write a spec. Use source mode (`"mode": "source"`), and set `ref` to the pinned commit when the working tree has unrelated edits.

## What the story answers

1. What is the subject for, and what problem does it solve for its callers?
2. Where is it defined: the class, function, decorator, config, or schema that makes it exist?
3. How is it wired up: what registers, schedules, routes to, or injects it, and what turns it on?
4. How does one run go from its trigger to its final effect: a database write, a message, a network call, or a response?
5. Who uses it, for which concrete use cases, and how does its output feed the next part of the system?

For a worker, for example, the map shows the task definition and its input type, the registry that makes the worker pick it up, every place that enqueues it, the run with its retries and limits, what it writes, and the code that reads that result.

## Workflow

1. **Pin the subject and the commit.** Restate the subject in one line. If the request could mean several things, pick the main one and say so, or ask. Default to the current checkout, and record its commit with `git rev-parse HEAD`. If relevant files have uncommitted edits, say whether the story includes them. For another branch, tag, or commit, open a read-only detached worktree under `/tmp/worktrees/<repository>/story-<slug>-<shortsha>`, following the `explainer` skill's worktree rules, and set the spec's `repo` to it.
2. **Map the territory.** Find the subject's definition, its registration and wiring, its entry points (routes, webhooks, CLI commands, schedules, queue consumers, UI events, agent tool calls), its inputs (request bodies, DTOs, rows, env vars, feature toggles; name a secret's key, never its value), its effects, its consumers, and its tests. Read the repository's `AGENTS.md` and any architecture doc it points to first.
   - **With a graph:** for Butler code, use the graph in the `mr-risk` skill's "Known graphs" table. Other repositories may have `graphify-out/graph.json` at their root. Use `graphify explain`, `graphify path`, or `graphify query --seed` as the `explainer` skill describes. Never cite a graph line number, and never build or rebuild a graph for a story.
   - **Without a graph:** run `python3 "$M" scan <repo> --under <subdir>` for a file-level import graph. Then use `git grep -n` across snake_case, CamelCase, CONSTANT_CASE, and kebab-case forms. Read about 20 lines around each hit, and classify it as a definition, registration, caller, guard, consumer, or test. Search source for dynamic dispatch (registries, `getattr`, string task names), because an import graph misses it.
3. **Choose the layers.** Pick the layers this code actually has, in the order data moves through them. For a full-stack feature, that may be `UI, API, Service, Worker, Schema`. For a pipeline, it may be `Trigger, Ingest, Transform, Store, Consumers`. For a library, it may be `Public API, Core, Adapters, External`. Put each node in exactly one layer. Schema, tables, and migrations go in the data layer, with notes on who writes and who reads them.
4. **Find the causal thread.** Order the path the way the system runs: definition and wiring, then the trigger, the run, the effect, and the consumers. Do not order it by filename. When there are independent flows, such as a scheduled path and a manual path, draw both. Put the main flow in `path` and mark the other flow's links with dashed edges. Explain a design choice only when the code, tests, docs, or commit history support it.
5. **Write the spec** at `/tmp/code-maps/<repository>-story-<slug>/spec.json`. Use 6–12 nodes, labeled edges that say what crosses them (`JSON`, `user_id`, `enqueue`, `upsert`, `props`), and the numbered path. Give every node on the path a `detail` of 2–4 short paragraphs: what this part does in the system, what it receives and from where, what it hands to the next step, and the definitions a reader needs to follow it. Link each line you discuss with `L123`. The detail panel carries the story, so the chat answer can stay short. Add a one-line note on each line a reader must understand: guards, branches, writes, outbound calls, retries, toggles, and the line that hands data to the next layer. Take every line number from a fresh read at the pinned commit.
6. **Check and render.** Run `python3 "$M" check <spec> --show-notes`. Fix every error, and move or rewrite every note or `L123` detail link that does not describe the line beside it. Then render with `python3 "$M" render <spec> --out /tmp/code-maps/<repository>-story-<slug>/index.html --open`. If a browser tool is available, load the page once, and confirm it has no console errors and that the first step opens on the right lines.
7. **Pick real use cases.** Choose two to four concrete use cases from real call sites, schedules, routes, or tests. Do not invent a use case the code does not have. If the subject has only one caller, say so.
8. **Recheck.** Confirm the pinned commit has not moved. If it has, reread the cited lines and render again.

## Chat answer

Keep it short, because the map carries the source.

- **Orientation** in two or three sentences: what the subject is for, what triggers it, and where one run ends. Name the pinned commit and the worktree path if you made one.
- **Map**: the absolute path of `index.html`, and one line on how to read it (layers are columns, the numbered path is the run, and clicking a line shows its note).
- **The run, step by step**: one line per numbered step, because the detail panel already has the full explanation. Say what that piece does, what it receives and from where, and what it hands to the next step. Cite each step with a clickable absolute `path:start-end`. Show a short real source excerpt only for the one or two steps that carry the main idea. Put the repository-relative `path:start-end` above it, use a contiguous block, and never stitch lines together with `...`.
- **How it is used**: the two to four use cases. For each, give the trigger and its cited call site, the steps it passes through, and the result.
- **Knobs and edges**, only when settings, toggles, limits, retries, or failure modes change behavior. Cite each one.
- **What is still unclear**, only for real gaps.

Tag claims lightly: **Verified** for something you ran or observed, **From code** for something you read, and **Inferred** for anything else, with what would confirm it. Never run anything that writes, deletes, deploys, or spends money. Use plain words, and explain a project term the first time it matters.
