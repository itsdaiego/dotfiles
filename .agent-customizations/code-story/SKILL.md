---
name: code-story
description: Guide someone through an existing feature, component, or architecture in the code base as a story, reading the real source in the order the system runs it. Cover how the thing is defined, how it is wired up and triggered, how its pieces link together, and its concrete use cases. Use when the user runs /code-story or asks "walk me through how X works", "tell me the story of X", "how does this worker/service/pipeline fit together", or "how is X defined and used". Read-only. Do not use for one MR or PR diff (review-story), an MR implementation summary or a narrow "where does X get set" question (explainer), or a ticket or thread (read-issue).
---

# Code story

Build a reading path through **code that already exists** at one exact commit. The subject is a feature, a component (a worker, a service, a pipeline, an agent tool, a provider integration), or a slice of architecture. The result is a guided tour of the real source in the order the system uses it. It is not a design review, a refactor proposal, or a list of files.

A good story answers five questions for the subject:

1. What is it for, and what problem does it solve for its callers?
2. Where is it defined: the class, function, decorator, config, or schema that makes it exist?
3. How is it wired up: what registers, schedules, routes to, or injects it, and what turns it on?
4. How does one run go from trigger to final effect: a database write, a message, a network call, a response?
5. Who uses it, for which concrete use cases, and how does its output link to the next part of the system?

For example, a story about a worker covers the task definition and its input type, the registry or decorator that makes the worker process pick it up, every place that enqueues it, the run itself with its retries and concurrency limits, what it writes or emits, and the code that reads that result.

## Workflow

1. **Pin the subject and the commit.** Restate the subject in one line. If the request could mean several things (two classes with the same name, a feature with separate web and voice paths), ask which one, or pick the main one and say so. Default to the current checkout. Record its exact commit with `git rev-parse HEAD`. If relevant files have uncommitted edits, say so and say whether the story includes them. For another branch, tag, or commit, open a read-only detached worktree under `/tmp/worktrees/<repository>/story-<slug>-<shortsha>`, following the `explainer` skill's worktree rules. Reuse a worktree that is already at that commit.
2. **Map the territory.** Find, for the subject:
   - its definition: the type, class, function, decorator, or schema;
   - its registration and wiring: registries, routers, dependency injection, schedules, queue bindings, plugin manifests, settings;
   - its entry points: HTTP routes, webhooks, CLI commands, cron or Hatchet schedules, queue consumers, event handlers, agent tool calls;
   - its inputs: request bodies, DTOs, database rows, environment variables, secrets, and feature toggles (name a secret's key, never its value);
   - its effects: writes, emitted events, outbound calls, returned values;
   - its consumers: code that reads those effects;
   - its tests, which show the intended behavior and the edge cases the authors protect.

   Search with `git grep -n` across the name's snake_case, CamelCase, CONSTANT_CASE, and kebab-case forms. Read about 20 lines around each hit and classify it as a definition, registration, caller, guard, consumer, or test. Follow the repository's own docs first: read the `AGENTS.md` for each directory you explain and any architecture doc it points to.
3. **Use the code graph when it covers the code.** For Butler code inside a graph's coverage, use `graphify explain`, `graphify path`, or `graphify query --seed` to find callers and connections. Find the graph in the installed `mr-risk` skill's Known graphs table; do not copy graph paths here. Check every suggested relationship against current source and cite the file's real line, never a graph line. The graph misses dynamic dispatch (registries, `getattr`, string-keyed task names), so search source for those. If the graph is missing, stale, or does not cover the code, say so and use source search. Never build or rebuild a graph for a story.
4. **Find the causal thread.** Order the story by how the system runs: definition, then wiring, then trigger, then the run, then the effect, then the consumers. Do not order it by filename or directory. Give independent flows (for example a scheduled path and a manual path) separate threads that share the scenes they have in common. Explain a design choice only when the code, its tests, its docs, or its commit history supports the reason. Otherwise name it an inference or a gap. `git log -S '<identifier>' --format='%h %ad %s' --date=short | tail -1` finds the commit that introduced a name when its history explains the shape.
5. **Pick real use cases.** Choose two to four concrete use cases from real call sites, schedules, routes, or tests, for example "the nightly sync enqueues it for every connected firm" or "the intake form calls it when a lead submits a document". Trace each one from its trigger to its result, either through the scenes or as a short path that names the call site. Do not invent a use case the code does not have. If the subject has only one caller, say so.
6. **Show the real source.** In each scene, show one contiguous section of real code in a fenced block with its language, usually 15–40 lines. Include the enclosing function or class header and the branch or call that matters, so the reader can see where values come from. Go longer when cutting would hide the point. Use separate blocks for noncontiguous sections. Never stitch lines together with `...` or `…`, render code as a Markdown blockquote, or paraphrase code inside a fence. Show a test only when its assertions show a behavior the production code does not make obvious.
7. **Cite every block.** Immediately before each fence, add the repository's source header with the repository-relative path and the verified line range, taken from a fresh read at the pinned commit. Follow any stricter local citation rule. In Pi Pocket, also give a clickable absolute path with `:start-end`, without `#L` anchors. For a worktree, cite paths inside that worktree.
8. **Tell the story after each block.** In full sentences, say what this code does in the system, what it receives and from where, what it returns or changes, and how the next scene picks that up. For each variable, function, type, or config value a reader must understand to follow the scene, find its definition and a relevant use in source, and explain in plain words what it holds and where its value comes from. Cite those definitions even when they live outside the scene. Do not define incidental locals or familiar library functions. Mention a guard, retry, fallback, cache, toggle, or failure path only when it changes what happens. Tag claims lightly: **Verified** for something you ran or observed (a test run, a read-only local request, a config check), **From code** for something you read, and **Inferred** for anything else, with what would confirm it. Never run anything that writes, deletes, deploys, or spends money.
9. **Recheck and humanize.** Before answering, confirm the pinned commit has not moved; if it has, reread the cited lines. Load the `humanizer` skill and apply it in embedded mode to the prose. Leave code, paths, identifiers, links, and exact technical facts untouched. Use plain words: say "part of the code" or "section" instead of "excerpt", and explain project terms when they first matter.

## Output

Open with a short orientation: what the subject is for, who or what triggers it, and the path one run takes from trigger to effect. Name the pinned commit (and the worktree path, if you created one). When the subject has more than three moving parts, add a small map of how they link together: a short Mermaid or text diagram, or a compact table of component, role, and where it is defined. Label each step in readable words, not only code names.

Then present **Read the code in this order** as normally 4–7 numbered scenes. Each scene leads with a source header and a fenced block of real code, then a connected explanation of what this piece does, where its important values and helpers come from, and how the next scene builds on it. Write a narrative, not a file-by-file list or repeated What/Why/How bullets.

After the scenes, add **How it is used** with the two to four use cases from step 5. For each one, name the trigger and its call site, the path it takes through the scenes, and the result. Cite each call site.

End with **Knobs and edges** only when there are settings, feature toggles, limits, retries, or failure modes that change behavior, each with its citation. Add **What is still unclear** only for a real gap, such as dynamic dispatch you could not resolve or a reason the code does not show. Keep the tour short enough that the reader still opens the code. For a small subject, use fewer scenes and fold the use cases into them.

Before sending, check the answer. Every scene contains a real fenced code block with a verified source header and enough surrounding code to place it. Every use case cites a real call site. Each important helper or value is explained from its verified definition. No blockquotes or hand-inserted `...` appear in code. The humanizer pass changed only prose.
