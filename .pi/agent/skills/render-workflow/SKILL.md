---
name: render-workflow
description: Run a one-off script inside a Render-hosted personal project by temporarily exposing it as a Render Workflow task or flow through the Render MCP. Use when Render has no shell or REPL and the user wants to inspect production data, calculate an aggregate, run a bounded repair, or repeat the temporary add, deploy, run, and remove workflow pattern.
---

# Render Workflow

Use Render Workflows as the remote execution surface when a Render-hosted project has no shell or REPL. Work directly in the personal project. Do not involve Wall-E, Devin, Eve, Butler, or work-only communication channels for personal repositories.

Prefer the configured Render MCP tools over browser automation. Do not use a cron job, worker, web endpoint, or committed debug route when a Workflow task or flow can perform the bounded operation.

## Safety boundary

A Workflow can execute with the deployed application's credentials and data access. Treat these as live writes even when the script itself only reads data:

- creating or updating a Workflow;
- deploying a Workflow version;
- starting a task or flow run;
- changing a service, branch, environment variable, or deployed configuration;
- canceling an active run.

Before any of those calls, show the user the exact operation and ask for confirmation immediately before running it. Earlier approval of the overall task does not authorize the live call.

Default to read-only scripts. Database writes, repairs, deletes, account changes, environment changes, and production configuration changes need a separate confirmation that states the exact mutation, expected scope, rollback or recovery plan, and trade-off.

Never return secrets, tokens, connection strings, customer data, full database rows, or unbounded logs. Return aggregate counts or small redacted summaries. Set a timeout, bound loops and result sizes, and avoid loading a large table into memory merely to count it.

Do not cancel a run without separate confirmation. Cancellation can leave a mutating operation half complete.

## 1. Discover the real deployment

Inspect before editing anything:

1. Read the target repository's `AGENTS.md` and relevant source.
2. Check `git status`, branch, remote, and deployment configuration.
3. Use Render MCP read tools to identify the workspace, existing Workflows, configured repository, branch, root directory, runtime, build command, run command, and latest ready version.
4. Inspect the application's real database or cache abstraction. Do not guess model names, tables, Redis prefixes, environment variables, or connection setup.
5. Check whether an existing Workflow already has the same safe task. Reuse it when its current ready version matches the intended code and environment.
6. Record unrelated local changes and preserve them.

Useful read tools include `list_workflows`, `get_workflow`, `list_workflow_versions`, `get_workflow_version`, `list_workflow_tasks`, `list_flows`, `get_workflow_run`, `get_flow_run`, and `list_logs`.

## 2. Design one bounded operation

Write down the execution contract before adding code:

- exact environment and data source;
- whether it is read-only or mutating;
- inputs and validation;
- maximum runtime and rows or keys examined;
- compact result shape;
- failure behavior;
- whether retrying is safe;
- cleanup steps.

Prefer a task for one bounded operation. Use a flow only when the operation genuinely needs multiple durable steps or child tasks.

Choose a unique, descriptive temporary task name such as `diagnostic_count_cached_puzzles_20261216`. Avoid generic names such as `script` or `debug`.

For Python 3.11+, use the repository's existing `render` package and `Workflows()` registration pattern. For Node, use the existing `@renderinc/sdk` workflow pattern. Do not add a second SDK or framework when the repository already has one.

Keep temporary code small and isolated. Add a focused local test for query construction or result formatting when practical. A read-only count should normally use a database-side `COUNT`, cache cardinality command, or bounded key scan appropriate to the real storage layer.

## 3. Prepare a remote version

Render builds Workflows from a remote Git repository, so local-only code cannot run there.

Use a temporary feature branch unless the repository already has an approved diagnostic branch workflow. Do not push the default branch without explicit authorization for that specific push.

Before committing or pushing, follow the repository's authorization and test rules. Keep the temporary execution change in its own commit so it can be reverted or removed cleanly. Do not mix it with product work.

Prefer creating a separate temporary Workflow instead of repointing an existing production Workflow. A separate resource avoids replacing the ready version used by normal jobs. Render MCP currently may not expose Workflow deletion; tell the user before creation that dashboard cleanup might be required. If leaving a temporary Render resource is unacceptable, stop and ask for another approach.

For a new Workflow, derive these values from the real application deployment:

- repository URL and temporary branch;
- root directory;
- runtime;
- build command;
- Workflow run command;
- region and workspace;
- required environment linkage without copying secret values into chat or code.

Use `create_workflow` for the initial resource. Use `create_workflow_version` only when a new version is actually needed and auto-deploy did not already create one. Do not trigger duplicate builds.

## 4. Confirm the live action

Immediately before the first mutating Render call, ask one concise question containing:

- the Workflow name and target workspace/environment;
- repository, branch, and commit;
- exact task or flow name;
- exact input;
- whether the script is read-only;
- expected bounded output;
- expected cost or runtime when known;
- what will remain afterward, including any resource that needs dashboard deletion.

Do not proceed until the user confirms that exact action.

## 5. Deploy and wait for readiness

After confirmation:

1. Create or update the Workflow only as approved.
2. Poll `list_workflow_versions` or `get_workflow_version` until the intended commit is `ready` or terminally failed.
3. Confirm the registered task or flow belongs to that ready version. Old versions can expose tasks with the same name, so filter by `workflowVersionId` when possible.
4. Stop on registration or build failure. Read bounded logs, report the error, and fix local code before another deploy. A retry that deploys or starts code needs a new immediate confirmation if its exact action changed.

## 6. Run and collect the result

Use `start_task_run` for a task or `start_flow_run` for a flow. Supply an idempotency key for a retry-safe operation when the tool supports it.

Poll `get_workflow_run` or `get_flow_run` until a terminal state. Task failure is returned as data, not necessarily as an MCP error.

For a small terminal result, use the inline result. If it is truncated, page through `get_workflow_run_results` or `get_flow_run_results`, preserving the returned `sha256` and `nextOffset`. Do not unwrap or reinterpret the API result blindly. Inspect the terminal status and the returned JSON shape.

Use `list_logs` only when the result or error needs explanation. Keep log queries narrow by Workflow and task run. Redact sensitive values before reporting.

## 7. Clean up and verify

After collecting the result:

1. Remove the temporary task, flow, tests, and dependency changes from the application branch.
2. Run the relevant checks.
3. Verify `git diff` and `git status` contain no temporary scaffold or unrelated edits.
4. Remove the remote temporary branch when authorized and no longer needed.
5. Restore any existing Workflow configuration changed for the run and wait for its normal version to become ready.
6. If a separate Workflow resource was created and MCP has no delete tool, give the user its Render Dashboard identity and ask them to delete it there. Never claim it was deleted when it was not.
7. Report the result, exact version or commit executed, run status, and remaining cleanup.

A temporary execution commit can remain in Git history even after its code is reverted. Do not describe that as "leaving no trace." State exactly what remains.

## Chesscan example: count cached puzzles

For Chesscan, inspect the current source before writing the task. At the time this skill was created, cached puzzles were persisted through the SQLAlchemy `Puzzle` model in `backend/app/db/models.py`, and Workflow registration lived in `backend/app/workflows/analysis.py`. Confirm both are still true.

A suitable read-only helper uses a database-side count and returns one integer:

```python
from sqlalchemy import func, select

from app.db.models import Puzzle
from app.db.session import SessionLocal


def _count_cached_puzzles() -> dict[str, int]:
    with SessionLocal() as db:
        total = db.scalar(select(func.count(Puzzle.id))) or 0

    return {"cached_puzzles_total": total}
```

Register it as a uniquely named temporary Workflow task with a short timeout. Add a focused test that proves the helper returns the scalar count without modifying the session. The expected live result is bounded:

```json
{"cached_puzzles_total": 123}
```

The number above is only an example. Never invent the real count. Creating or deploying the temporary Workflow and starting this read-only task still require exact-action confirmation because they execute code in the deployed Render environment.

## Render MCP tool map

- Discover: `list_workflows`, `get_workflow`, `list_workflow_versions`, `list_workflow_tasks`, `list_flows`
- Deploy: `create_workflow`, `update_workflow`, `create_workflow_version`
- Run: `start_task_run`, `start_flow_run`
- Poll: `get_workflow_version`, `get_workflow_run`, `get_flow_run`
- Results: `get_workflow_run_results`, `get_flow_run_results`
- Diagnose: `list_logs`
- Cancel only after separate confirmation: `cancel_task_run`

Tool availability and schemas can change. Search and describe the configured Render MCP tools before acting rather than relying only on this list.
