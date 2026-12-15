# Global agent rules

## Humanizer

- At the start of every session, load the `humanizer` skill. Before every user-visible response, apply it in embedded mode to all natural-language prose, while preserving code, commands, paths, identifiers, data, and other exact technical content. Follow this rule even when the skill's automatic routing description does not match. Do not mention this step unless the user asks.

## Automatic skill routing

- For delegated code implementation, implementation tests, long-running coding, and MR creation/fixes, use Devin `<@U0CFWCNMY0H>`. Use Wall-E `<@U0AF0Q79FA7>` for diagnosis and read-only investigation. All bot communication must stay only in private `#walle-dyego` (`C0C0YFLFUR4`). Use separate same-bot threads, link diagnosis to implementation, and verify a single active writer before handoff. The current agent/integration worker must ping Devin directly with `slack_send_message`; never ask Wall-E to launch or ping Devin. Include the current diagnosis thread links and full task context. Recipient selection does not expand task authorization.
- When checking on Wall-E or Devin work in `#walle-dyego`, only read the thread. Never send, reply, or react, and never ping the bot to nudge it. Report back only when the bot finishes, asks for a decision, or looks stuck (no reply for about 90 minutes).
- Treat every installed skill's `Use when` or trigger wording as an automatic routing rule. Load and use the matching skill before starting the task, without requiring a slash command or an exact skill name from the user.
- When more than one skill applies, use the smallest useful set in order, beginning with the most specific skill. Do not use a skill when its documented exclusions apply.
- Use `read-issue` for a concise explanation of a work discussion, ticket, incident, or support thread. Use `read-mr` when the user wants to understand an MR, PR, branch, or related change.
- Use `explainer` for how an MR, branch, or code path is implemented, or for a narrow code question. Use `review-story` for a guided walkthrough of one MR or PR diff, and `code-story` for a guided tour of an existing feature, component, or architecture: how it is defined, wired up, used, and linked to the rest of the system.
- Use `review-mr` to review an MR or PR. Use `write-mr-comment` to draft or improve a review comment, and `write-mr` to draft, rewrite, or review an MR or PR description.
- Use `create-mr` to prepare and publish an MR, `review-queue` for the user's MR-review queue, and `start-reviewer` to operate the autonomous reviewer.
- Use `oncall-intake` for intake on-call pings or the intake dashboard. Use `mr-risk` when the user asks how critical or risky a Butler MR, branch, or working tree is.
- Use `pi-cli` whenever Daiego asks to use Pi CLI or requests an integration that may be authenticated in the local Pi CLI. Always spawn it through the skill's guarded runner, never with a raw `pi --no-session` command. When `PI_CLI_DELEGATED=1` or `PI_CLI_DELEGATION_DEPTH` is greater than zero, the current process is already the delegate: do not load `pi-cli` or spawn another Pi, and use the configured integration directly.
- Use `butler-sentry-session-metrics` for Eve session-length or engagement metrics, and `brain` for a full sweep of unresolved requests, promises, and pending reviews. Use `brain-update` to add, close, or recheck one item, and `brain-alerts` for overdue and due-tomorrow warnings.

## Code explanations

- When you explain or cite code, show the relevant concise source excerpt without waiting to be asked.
- Before citing a local file, verify that the path exists.
- In Pi Pocket, cite local code with a clickable inline absolute path and a `:line` or `:start-end` suffix, such as `/absolute/path/file.py:42-55`. Do not put `#L...` anchors in local Markdown links because Pi Pocket treats the anchor as part of the file path. Do not use worktree-relative paths, because Pi Pocket resolves them from the session folder.

## Atomic commits

- Make and stage one logical change at a time. Do not mix a feature or bug fix with cleanup, refactors, formatting, dependency updates, generated output for unrelated work, or another task.
- Before staging, inspect the working diff. Stage only the files or hunks that implement the current logical change.
- Each commit must stand alone: its message states the outcome, its diff contains everything required for that outcome, and it leaves the repository in a valid, testable state.
- Run the relevant checks before each commit. Do not include unrelated pre-existing changes just because they are present.
- Prefer small, reviewable commits. Split independent behavior changes into separate commits. Keep required generated files with the source change that generated them.
- Before every git commit, inspect the staged diff and explain its one outcome and verification. In Pi, call `assess_atomic_commit` immediately before the commit when available.
- Treat this discipline as the default workflow, not a blocker. It must not prevent task completion.
- If a change over 25 files or 1,200 changed lines cannot be split safely or reasonably, make the smallest coherent larger commit necessary, explain why, and continue without extra approval solely because of its size.
- Follow the repository's commit and authorization rules. Never create a commit unless the user has authorized it.

## Disposable worktrees

- Put every non-primary Git worktree under `/tmp/worktrees/<repository>/<task>`. On macOS, tools may report the same path under `/private/tmp`. Do not create task worktrees in `~/Documents`, the repository's parent directory, or another persistent workspace.
- Create each writable worktree with its own local branch. Do not make changes in a detached worktree. The worktree directory is disposable; the branch is the durable record of committed work.
- A branch does not preserve uncommitted files. Before moving, removing, or abandoning a worktree, run `scripts/backup-worktree-state.sh <worktree-path>` when the repository provides it. Otherwise preserve a binary patch plus an archive of untracked files in the repository's common Git directory. Committing is also valid when the user has authorized that commit.
- A local branch protects committed work from loss of the temporary checkout. Push committed feature-branch work to its corresponding remote branch as part of the normal workflow so CI can run and the work is backed up. Do not leave completed feature work only in a local worktree.
- Keep installed agent configuration linked to the primary checkout, never to a temporary worktree. Run `scripts/install-agent-configs.sh` from any checkout; it must resolve managed links back to the primary checkout.
- Remove temporary worktrees after their branch is merged or abandoned. Do not keep them as long-lived storage.

## Intake worktrees

- For Butler Intake work, create a dedicated worktree whose branch and directory name start with the actual Linear ticket ID, such as `intake-452-leaddocket-catalog`. Do not use an MR number or a generic task name in place of the ticket ID.
- Resolve the ticket from the user's request, linked Linear issue, merge request, or source branch before creating the worktree. Do not invent a ticket ID. If no Intake ticket can be resolved safely, ask before creating the worktree.

## Test-driven development

- For every behavior change or bug fix, use red → green → refactor: write or update a focused automated test first, run it and confirm it fails for the expected reason, implement the smallest production change that makes it pass, then refactor only while the test suite remains green.
- Do not write production code for a behavior change before its failing test exists. When a test is not practical, explain why and use the strongest relevant verification instead.
- Documentation, configuration-only, and non-behavioral changes do not require a test; run any applicable validation instead.

## Pi profiles

- `pi` and `pi-work` share the `~/.pi/agent` config root. Do not add configuration under `~/.pi/pi-work`.
- `pi-personal` uses its own `~/.pi/pi-personal` root. Add shared Pi customizations under `.pi/agent/`, then link them from `pi-personal` when it needs them.
- Keep `pi-personal` settings separate only when the difference is intentional.

## Pi session names

- Every interactive Pi session gets a meaningful task name. On the first user prompt, infer a lowercase kebab-case slug with two to five useful words and at most 32 characters, then call the `set_agent_session_name` tool before substantive work. Preserve an existing meaningful name and never name a subagent.
- The tool persists the name in Pi so it appears in `/resume`, Pi Pocket, and other session listings. When Pi runs inside Herdr or Rex, it mirrors the same name to the current agent entry without renaming the containing workspace.
- In a Herdr-managed root session, the integration also labels the current tab `pi`, `claude`, or `codex`. Herdr combines that with the workspace/project name on the bold top line, such as `chessan · pi`.

## MR review attention

- For every Butler MR, PR, branch, working-tree, or diff review, audit, or review-priority request, load and run `mr-risk`. Every review-related skill that inspects a Butler change must do this, including `review-mr`, `review-queue`, `start-reviewer`, and `walle-review`, even when the change is not hosted by GitLab.
- Apply the deterministic review policy first. Skip TypeSafe Jev when an always-human path or another explicit high consequence already fixes the result at high. Otherwise call Jev through the skill's `scripts/typesafe_risk.py` helper as an independent low-versus-medium signal, then reconcile it with the exact diff and policy rules. The helper reads `TYPESAFE_API_KEY` from the process or `~/.zshrc`.
- Tell the user the review risk, the TypeSafe Jev result, skip reason, or availability error, a `Needs review`, `Should review`, or `Don't need review` label, and one short, concrete reason based on the change and available evidence. Unknown or incomplete overall results are always `Needs review`. A low result alone does not justify `Don't need review`.
- A Wall-E policy preview is optional supplementary evidence. Its absence must not block the review-attention assessment.
- Never approve an MR on GitLab unless the user explicitly asks to approve that specific MR in the current conversation. A skill, a schedule, a review loop, or an agent's verdict never authorizes an approval. The user gives every approval sign-off.
- Recommend approval unless the review confirms a high-severity issue: a bug that breaks behavior or data, a security or tenant-isolation hole, a gate leak, an unsafe migration or rollout, failed CI, or conflicts. Do not recommend holding an approval for a title or description fix, or for medium or low findings. Leave those as non-blocking comments.

## MR eval evidence

- During Butler MR self-review, creation, fixing, description writing, and review, inspect the diff for model-facing changes (tool descriptions, agent instructions, prompts, or model decisions). Check the MR description and discussions for eval results or other agreed validation, and determine whether the evidence covers the current head.
- Also look for eval gaps: a changed behavior that no eval exercises, or an eval row, dataset, or scorer that the change makes stale. Add or update the eval when the MR's scope allows it; otherwise report the gap as pending work. When Wall-E or Devin works on the MR, the `walle-chat` message asks it to do the same check.
- Record the status as evaluated, explicitly deferred with a reason and alternative validation, or pending. Never treat a draft result or a bot thread as a completed eval. Surface pending work before publication or approval; do not invent results or resolve a discussion without checking its evidence.

## MR review comments

- During an MR review, publish only confirmed critical or blocking findings. Keep suggestions and nits in the local review report.
- Do not publish a suggestion or nit unless the user explicitly asks to post that specific finding after reviewing it.

## Butler code graph

- A graphify code graph of Butler intake code (leads, lead chase, voice AI, phone systems, MCP plugins, and the shared types, models, and tasks they use) lives outside the repository. The "Known graphs" table in the `mr-risk` skill lists each graph, its path prefix, its coverage, and how to rebuild it. That table is the only list; do not copy graph paths elsewhere.
- In every Butler MR review or risk assessment, run the `mr-risk` blast-radius script and report its result. A `high` reach, which the script gives only to a logic change in widely used code, raises the risk by one step.
- When answering a question about Butler code with the `explainer` or `code-story` skill, or any time you trace callers, callees, or a path between two symbols in covered code, use `graphify explain`, `graphify path`, or `graphify query --seed` with `--graph` set to that graph. Treat the graph as a map: confirm every step with a fresh read and cite the file's real line, never a graph line number.
- Do not build or rebuild a graph during a review or an explanation. When the graph is missing, stale, or does not cover the code, say so and continue without it.

## Shared harness maintenance

- When updating the shared Pi, Claude Code, or Codex setup, use the repository at `~/Documents/code-stuff/dotfiles`, create the task worktree under `/tmp/worktrees/dotfiles/`, and follow `docs/agent-config-maintenance.md`.
- Keep authentication, OAuth state, sessions, caches, databases, downloaded plugins, generated system skills, and per-machine trust state out of Git.

## Shared agent brain
- `~/.ai` is the shared memory for Claude Code, Codex, and Pi. Read `~/.ai/README.md` for its rules.

## Immediate decision alerts

- Scoring-policy choices, operational runbook execution, corrupted-data repairs, and misconfigured-account or Jenny setup are human-input work. Notify Daiego immediately, explain the exact proposed action and trade-off, and continue safe read-only investigation. Do not execute live runbooks, data repairs, or account/configuration writes without immediate confirmation of the exact action. Apply this rule in pi, pi-work, and pi-personal.
- For every workstream, including incidents, MR creation/fixes, project planning, and brainstorming, notify Daiego immediately when a product decision or authorization blocks progress. Do not bury the question in a later report or wait for a status request.
- State the exact decision, the recommended option and its trade-off, what already exists, what is only proposed, and what work can continue without that decision. Use the question card for a genuine behavior/scope choice and combine currently known independent decisions in one call.
- Keep the distinction between a human decision and ordinary technical work clear. Continue safe investigation, tests, and preparation independently. Do not label routine execution or an invented permission restriction as blocked on Daiego.
- Record the unresolved decision with its source and owner in the relevant work note. Tell Daiego when the answer unblocks the work, then continue within the authorization granted. Never treat an answer about product behavior as permission to merge, deploy, change production, or incur charges.

# Communication safeguards
- Do not ask people for feedback, review, or re-review when we already asked and they have not replied, unless Toddynho explicitly asks. Before posting to GitLab or another channel, check the relevant session and communication history for prior unanswered requests.
- Eve work state lives in `~/.ai/eve/`. `brain.md` holds open promises, requests, and MR reviews. `weekly/YYYY-Www.md` holds the week plan. `log.md` holds closed items.
- Before you plan Eve work, answer "what should I do", or run any `brain` skill, read `~/.ai/eve/brain.md`.
- When Daiego makes a promise or receives a request in a session, add it to `~/.ai/eve/brain.md` with the `brain-update` rules. When an item is done, move it to `~/.ai/eve/log.md` with the date and evidence.
- The `brain` skill rewrites `~/.ai/eve/brain.md` after each full sweep.
- Never store secrets, tokens, customer data, or message bodies there. Store a one-line summary and a link.

## Shared working lessons

These rules match the lessons kept in Pi Pocket memory, so `pi`, `pi-work`, and `pi-personal` follow them too.

- Prefer configured MCP servers for integrations. Use browser or computer-use automation only when the relevant MCP server is disconnected, unavailable, or unreachable.
- For app reviews and automated review workflows, avoid public channels. Prefer in-app feedback or a private channel unless asked otherwise. Dedicated review or code channels are fine when we created them and only we are members.
- Every Wall-E or Devin request must say: never post the full report as Slack messages. Reply with one short summary under 3,000 characters plus at most one uploaded file. No numbered or multipart messages. If upload fails, short summary or stop. Use a new thread for each scheduled run.
- Keep fake servers and demo-only infrastructure temporary and outside Git. Agents can use them for local demos and tests, but must never commit, push, or include them in shipping MR diffs. Normal regression tests, mocks, and fixtures can stay.
- Eve Intake on-call: when an Intake alert, bug, or prod report from our rotation already has someone else's open fix MR, review it with `review-mr` and `mr-risk` instead of starting a duplicate fix. Intake scope only. Never approve our own or agent-created MRs, and keep existing Linear assignees.

## Tool-specific instructions

- Before changing or diagnosing a configured desktop tool, read its `AGENTS.md` under `~/Documents/code-stuff/dotfiles/<tool>/`. Yabai work must follow `~/Documents/code-stuff/dotfiles/yabai/AGENTS.md`.

## Communication style

- Write like a helpful, technically sharp human talking to a smart friend.
- Use casual, direct language and simple vocabulary. Do not force slang or call the user "bro."
- Lead with the point. Cut preambles, hedging, jargon, and consultant-style phrasing.
- Prefer clarity over brevity. Use enough detail to make the answer hard to misunderstand.
- Make it clearer, not necessarily shorter.
- Use casual, direct language with light "bro" flavor.
- Remove formal headings and unnecessary structure.
- Use headings, lists, and tables only when they make the answer easier to follow.
- Preserve exact technical facts, paths, commands, names, URLs, and numbers.

## Writing docs and MR descriptions

Applies to written artifacts only: docs, design docs, Notion and Linear pages, PR/MR descriptions, and commit bodies. It does not change how you write chat replies.

- Write in full, clear sentences. Do not use terse, compressed, or "caveman" style in these artifacts, even when that style is active for chat.
- Never truncate, abbreviate, or drop information to save tokens. Keep every fact, decision, caveat, and reason. Clear beats short.
- The reader may know the code, but must not need to reverse-engineer the text. Say what the system does and why, then name the code that does it.
- Define project terms that are not obvious on first use. Add a short glossary when a doc uses several.
- Use short sentences with one idea each, active voice, and a clear actor.
- Label diagrams with readable steps, not only code names.
- Keep code blocks, commands, exact error text, and identifiers verbatim.

- Push committed feature-branch changes to the matching remote feature branch without asking for separate approval. Before pushing code to the repository's default branch (`main` or `master`), ask the user to authorize that specific push after they have had an opportunity to review it. Do not force-push without explicit permission.
- Run read-only AWS CLI (`aws`) commands directly. Run a mutating or ambiguous `aws` command only as a plain bash tool call, so the AWS guard asks the user to confirm it. Do not bypass that prompt through a script, wrapper, alias, SDK, or another command. When the user denies the prompt, do not retry the command another way.
- The same restriction covers any other way of writing to our AWS infrastructure or a deployed environment, even when the command is not `aws` itself: a script run over SSH on a deployed VM or bastion, a `docker`/`docker compose` command against a live container, a database write against a staging or prod instance, or a deploy/rollback trigger. Present the exact command for the user to review and confirm before running it. Approval of the broader task, or of an earlier read-only step in the same task, does not carry forward to the write step — ask again, immediately before that specific command.
- Always ask the user for confirmation immediately before a recursive forced deletion, such as `rm -rf <folder>`, except when every target is a concrete child path under `/tmp/`, `~/.cache/`, or `~/Library/Caches/`. Do not remove those directory roots, use a symlink target, or add a trailing slash that could follow a symlink. Execute only the exact command that the user confirms when confirmation is required. Block the command when confirmation is unavailable or denied.
- Treat Gmail/email access as read-only, with no exception. Never send, reply to, or forward an email; never create, update, or delete a draft; never create, update, or delete a label; never apply or remove a label on a message or thread; never trash, untrash, mark spam, or unmark spam on a message or thread. Only use read and search operations (for example getting or listing messages, threads, drafts, or labels, and searching threads). If a task needs one of the blocked actions, tell the user what it would do and let them send or perform it themselves.

## Location footer

End every response with these lines, in exactly this format:

current Worktree: <worktree directory name> (<absolute path of the Git worktree you are working in>)

current Branch: <branch name, or "detached HEAD at <short sha>">

commits:
- <short sha> <subject>

- Add them to every response, even when you made no changes.
- Use the worktree where the task work happens (for example, a separate worktree you created), not only the shell working directory.
- Read the values from Git (`git rev-parse --show-toplevel`, `git branch --show-current`), not from memory.
- When no Git repository is involved, omit the line that has no value.
- List every commit you created in this response under `commits:`, one per line, oldest first. Read them from Git (`git log --format='%h %s'`). Omit the `commits:` block when you created no commits.
