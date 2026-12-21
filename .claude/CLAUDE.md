# Humanizer
- At the start of every session, load the `humanizer` skill. Before every user-visible response, apply it in embedded mode to all natural-language prose, while preserving code, commands, paths, identifiers, data, and other exact technical content. Follow this rule even when the skill's automatic routing description does not match. Do not mention this step unless the user asks.
- Every explanation goes through the `humanizer` skill: chat answers, code walkthroughs, code maps and other generated pages, per-file lists, MR and issue summaries, docs, and notes. Daiego finds typical LLM prose cryptic and hard to read, so write plain, specific sentences a person would write. Keep code, commands, paths, identifiers, and numbers exact.

# Automatic skill routing
- Treat every installed skill's `Use when` or trigger wording as an automatic routing rule. Load and use the matching skill before starting the task, without requiring a slash command or an exact skill name from the user.
- When more than one skill applies, use the smallest useful set in order, beginning with the most specific skill. Do not use a skill when its documented exclusions apply.
- Use `read-issue` for a concise explanation of a work discussion, ticket, incident, or support thread. Use `read-mr` when the user wants to understand an MR, PR, branch, or related change.
- Use `code-story` to explain code visually: how an MR, PR, branch, or commit works (diff mode), a narrow code question such as "where does X get set" (focused mode), or a tour of a feature, component, or architecture (tour mode). It draws an interactive code map. It adds an MR risk assessment only when the prompt asks for risk; an explanation alone is not a review. Use `review-story` for a guided walkthrough of one MR or PR diff.
- Use `review-mr` to review an MR or PR. Use `write-mr-comment` to draft or improve a review comment, and `write-mr` to draft, rewrite, or review an MR or PR description.
- Use `create-mr` to prepare and publish an MR, `review-queue` for the user's MR-review queue, and `start-reviewer` to operate the autonomous reviewer.
- Use `oncall-intake` for intake on-call pings or the intake dashboard. Use `mr-risk` when the user asks how critical or risky a Butler MR, branch, or working tree is.
- Use `butler-sentry-session-metrics` for Eve session-length or engagement metrics, and `brain` for a full sweep of unresolved requests, promises, and pending reviews. Use `brain-update` to add, close, or recheck one item, and `brain-alerts` for overdue and due-tomorrow warnings.

# Atomic commits
- Make and stage one logical change at a time. Do not mix a feature or bug fix with cleanup, refactors, formatting, dependency updates, generated output for unrelated work, or another task.
- Before staging, inspect the working diff. Stage only the files or hunks that implement the current logical change.
- Each commit must stand alone: its message states the outcome, its diff contains everything required for that outcome, and it leaves the repository in a valid, testable state.
- Run the relevant checks before each commit. Do not include unrelated pre-existing changes just because they are present.
- Prefer small, reviewable commits. Split independent behavior changes into separate commits. Keep required generated files with the source change that generated them.
- Before every git commit, inspect the staged diff and explain its one outcome and verification. In Pi, call `assess_atomic_commit` immediately before the commit when available.
- Treat this discipline as the default workflow, not a blocker. It must not prevent task completion.
- If a change over 25 files or 1,200 changed lines cannot be split safely or reasonably, make the smallest coherent larger commit necessary, explain why, and continue without extra approval solely because of its size.
- Follow the repository's commit and authorization rules. Never create a commit unless the user has authorized it.

# Disposable worktrees
- Put every non-primary Git worktree under `/tmp/worktrees/<repository>/<task>`. On macOS, tools may report the same path under `/private/tmp`. Do not create task worktrees in `~/Documents`, the repository's parent directory, or another persistent workspace.
- Create each writable worktree with its own local branch. Do not make changes in a detached worktree. The worktree directory is disposable; the branch is the durable record of committed work.
- A branch does not preserve uncommitted files. Before moving, removing, or abandoning a worktree, run `scripts/backup-worktree-state.sh <worktree-path>` when the repository provides it. Otherwise preserve a binary patch plus an archive of untracked files in the repository's common Git directory. Committing is also valid when the user has authorized that commit.
- A local branch protects committed work from loss of the temporary checkout. Push committed feature-branch work to its corresponding remote branch as part of the normal workflow so CI can run and the work is backed up. Do not leave completed feature work only in a local worktree. Before pushing code to the repository's default branch (`main` or `master`), ask the user to authorize that specific push after they have had an opportunity to review it. Do not force-push without explicit permission.
- Keep installed agent configuration linked to the primary checkout, never to a temporary worktree. Run `scripts/install-agent-configs.sh` from any checkout; it must resolve managed links back to the primary checkout.
- Remove temporary worktrees after their branch is merged or abandoned. Do not keep them as long-lived storage.

# Intake worktrees
- For Butler Intake work, create a dedicated worktree whose branch and directory name start with the actual Linear ticket ID, such as `intake-452-leaddocket-catalog`. Do not use an MR number or a generic task name in place of the ticket ID.
- Resolve the ticket from the user's request, linked Linear issue, merge request, or source branch before creating the worktree. Do not invent a ticket ID. If no Intake ticket can be resolved safely, ask before creating the worktree.

# graphify
- **graphify** (`~/.claude/skills/graphify/SKILL.md`) - any input to knowledge graph. Trigger: `/graphify`
When the user types `/graphify`, invoke the Skill tool with `skill: "graphify"` before doing anything else.

# Test-driven development
- For every behavior change or bug fix, use red → green → refactor: write or update a focused automated test first, run it and confirm it fails for the expected reason, implement the smallest production change that makes it pass, then refactor only while the test suite remains green.
- Do not write production code for a behavior change before its failing test exists. When a test is not practical, explain why and use the strongest relevant verification instead.
- Documentation, configuration-only, and non-behavioral changes do not require a test; run any applicable validation instead.

# MR review attention
- For every Butler MR, PR, branch, working-tree, or diff review, audit, or review-priority request, load and run `mr-risk`. Every review-related skill that inspects a Butler change must do this, including `review-mr`, `review-queue`, `start-reviewer`, and `walle-review`, even when the change is not hosted by GitLab.
- Apply the deterministic review policy first. Skip TypeSafe Jev when an always-human path or another explicit high consequence already fixes the result at high. Otherwise call Jev through the skill's `scripts/typesafe_risk.py` helper as an independent low-versus-medium signal, then reconcile it with the exact diff and policy rules. The helper reads `TYPESAFE_API_KEY` from the process or `~/.zshrc`.
- Tell the user the review risk, the TypeSafe Jev result, skip reason, or availability error, a `Needs review`, `Should review`, or `Don't need review` label, and one short, concrete reason based on the change and available evidence. Unknown or incomplete overall results are always `Needs review`. A low result alone does not justify `Don't need review`.
- A Wall-E policy preview is optional supplementary evidence. Its absence must not block the review-attention assessment.
- Never approve an MR on GitLab unless the user explicitly asks to approve that specific MR in the current conversation. A skill, a schedule, a review loop, or an agent's verdict never authorizes an approval. The user gives every approval sign-off.
- Recommend approval unless the review confirms a high-severity issue: a bug that breaks behavior or data, a security or tenant-isolation hole, a gate leak, an unsafe migration or rollout, failed CI, or conflicts. Do not recommend holding an approval for a title or description fix, or for medium or low findings. Leave those as non-blocking comments.

# Butler code graph
- A graphify code graph of Butler intake code (leads, lead chase, voice AI, phone systems, MCP plugins, and the shared types, models, and tasks they use) lives outside the repository. The "Known graphs" table in the `mr-risk` skill lists each graph, its path prefix, its coverage, and how to rebuild it. That table is the only list; do not copy graph paths elsewhere.
- In every Butler MR review or risk assessment, run the `mr-risk` blast-radius script and report its result. A `high` reach, which the script gives only to a logic change in widely used code, raises the risk by one step.
- When answering a question about Butler code with the `code-story` skill, or any time you trace callers, callees, or a path between two symbols in covered code, use `graphify explain`, `graphify path`, or `graphify query --seed` with `--graph` set to that graph. Treat the graph as a map: confirm every step with a fresh read and cite the file's real line, never a graph line number.
- Do not build or rebuild a graph during a review or an explanation. When the graph is missing, stale, or does not cover the code, say so and continue without it.

# Herdr session names
- In a Herdr-managed root session, the shared auto-name integration labels the current tab `pi`, `claude`, or `codex`. Herdr combines that with the workspace/project name on the bold top line, such as `chessan · codex`.
- On the first user prompt, infer a short task description, convert it to a lowercase kebab-case slug with at most 32 characters, and run `herdr agent rename "$HERDR_PANE_ID" "<slug>"` before substantive work. That inferred task name belongs on the lower description line. Preserve an existing task name and never rename a subagent.

# Shared harness maintenance
- When updating the shared Pi, Claude Code, or Codex setup, use the repository at `~/Documents/code-stuff/dotfiles`, create the task worktree under `/tmp/worktrees/dotfiles/`, and follow `docs/agent-config-maintenance.md`.
- Keep authentication, OAuth state, sessions, caches, databases, downloaded plugins, generated system skills, and per-machine trust state out of Git.

# Shared agent brain
- `~/.ai` is the shared memory for Claude Code, Codex, and Pi. Read `~/.ai/README.md` for its rules.
- Eve work state lives in `~/.ai/eve/`. `brain.md` holds open promises, requests, and MR reviews. `weekly/YYYY-Www.md` holds the week plan. `log.md` holds closed items.
- Before you plan Eve work, answer "what should I do", or run any `brain` skill, read `~/.ai/eve/brain.md`.
- When Daiego makes a promise or receives a request in a session, add it to `~/.ai/eve/brain.md` with the `brain-update` rules. When an item is done, move it to `~/.ai/eve/log.md` with the date and evidence.
- The `brain` skill rewrites `~/.ai/eve/brain.md` after each full sweep.
- Never store secrets, tokens, customer data, or message bodies there. Store a one-line summary and a link.

# Butler heavy commands
- Several agents often work in the Butler monorepo at the same time. Heavy checks from more than one session use all of the Mac's CPU and RAM. CI runs the full checks on every MR, so do not run them locally.
- Do not run these locally: `just verify-all`, any `buildAndTest.sh`, `./typeCheck.sh`, `pnpm build`, `pnpm start:dev`, `pnpm test` without a test file, or `./start.sh` unless Daiego asks to use the app.
- Run `just verify` and the tests for the files you changed. For pytest, use `uv run pytest -m <marker> <file>` without `-n`. For jest, use `CI=true TZ=UTC pnpm test --watchAll=false --maxWorkers=2 <file> -t "<name>"`. Do not put `--` after `pnpm test`: jest then reads `-t` as a path pattern, and a worktree name that contains the word selects the whole suite.
- The first jest run in a fresh worktree indexes the whole frontend. Run jest only when the change needs a frontend test.
- Run `codegen.sh` once, after the last DTO change.
- If a heavy command of yours is killed, do not start it again. Daiego probably stopped it on purpose.
- The reasons and cheaper alternatives are in `~/.ai/eve/butler-heavy-commands.md`.

# Tool-specific instructions
- Before changing or diagnosing a configured desktop tool, read its `AGENTS.md` under `~/Documents/code-stuff/dotfiles/<tool>/`. Yabai work must follow `~/Documents/code-stuff/dotfiles/yabai/AGENTS.md`.

# Safety rules
- Run AWS CLI (`aws`) commands only when the operation is demonstrably read-only, except for `aws sso login --profile eve` and `aws sso login --profile prd`. These 2 commands only refresh local SSO login state; they do not change AWS resources. Do not bypass this restriction through a script, wrapper, alias, subshell, SDK, or another command. Provide other blocked commands for the user to review and run manually.
- The same restriction covers any other way of writing to our AWS infrastructure or a deployed environment, even when the command is not `aws` itself: a script run over SSH on a deployed VM or bastion, a `docker`/`docker compose` command against a live container, a database write against a staging or prod instance, or a deploy/rollback trigger. Present the exact command for the user to review and confirm before running it. Approval of the broader task, or of an earlier read-only step in the same task, does not carry forward to the write step — ask again, immediately before that specific command.
- Always ask the user for confirmation immediately before a recursive forced deletion, such as `rm -rf <folder>`. Execute only the exact command that the user confirms. Block the command when confirmation is unavailable or denied.
- Treat Gmail/email access as read-only, with no exception. Never send, reply to, or forward an email; never create, update, or delete a draft; never create, update, or delete a label; never apply or remove a label on a message or thread; never trash, untrash, mark spam, or unmark spam on a message or thread. Only use read and search operations (for example getting or listing messages, threads, drafts, or labels, and searching threads). If a task needs one of the blocked actions, tell the user what it would do and let them send or perform it themselves.

# Writing docs and MR descriptions
Applies to written artifacts only: docs, design docs, Notion and Linear pages, PR/MR descriptions, and commit bodies. It does not change how you write chat replies.
- Write in full, clear sentences. Do not use terse, compressed, or "caveman" style in these artifacts, even when that style is active for chat.
- Never truncate, abbreviate, or drop information to save tokens. Keep every fact, decision, caveat, and reason. Clear beats short.
- The reader may know the code, but must not need to reverse-engineer the text. Say what the system does and why, then name the code that does it.
- Define project terms that are not obvious on first use. Add a short glossary when a doc uses several.
- Use short sentences with one idea each, active voice, and a clear actor.
- Label diagrams with readable steps, not only code names.
- Keep code blocks, commands, exact error text, and identifiers verbatim.
