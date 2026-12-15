---
name: pi-cli
description: Use the user's configured Pi CLI instance for requests that explicitly ask to use Pi CLI, or when a task depends on integrations already authenticated in that CLI. Spawn a fresh non-interactive Pi CLI process instead of trying to connect to the same MCP service from the current session.
---

# Use the configured Pi CLI

Use this skill when Daiego asks to use Pi CLI, or when he asks you to use an integration that is available in his local Pi CLI but is not connected to the current session. Examples include "use Pi CLI", "check Slack in the CLI", and "ask Wall-E through Pi CLI".

## Prevent recursive delegation

If `PI_CLI_DELEGATED=1` or `PI_CLI_DELEGATION_DEPTH` is greater than zero, do not run this skill and do not spawn another Pi process. The current process is already the isolated delegate. Use its configured integrations directly. If the needed integration is unavailable, return that exact error to the parent process.

Never invoke `pi --no-session` directly for this workflow. The guarded runner blocks recursive delegation and stops its delegated process tree if it exceeds 100 processes. A global Pi extension also monitors every session and stops its child processes when they exceed the same hard limit.

## Run a separate Pi process

1. Use the shell tool to run `~/.pi/agent/skills/pi-cli/scripts/run-isolated-pi.sh '<task prompt>'`. This starts a guarded, non-interactive Pi CLI process. It uses the profile of the current agent by default and does not add a session to CLI history.
2. The guarded runner inherits the current Pi process environment. In personal Pi Pocket, verify `PI_CODING_AGENT_DIR="$HOME/.pi/pi-personal"` is set before invoking it. In regular Pi or `pi-work`, use `PI_CODING_AGENT_DIR="$HOME/.pi/agent"`. Keep `PI_CODING_AGENT_SESSION_DIR="$HOME/.pi/agent/sessions"` for both profiles so both reuse the shared CLI session history. Confirm the runner receives the intended profile before relying on its integrations. Never infer the profile from the shell or active repository.
3. Put the user's request and needed context in the prompt. State that this process is already delegated and must use integrations directly, without invoking `pi-cli` or spawning another Pi.
4. Keep the prompt scoped to the request. For reads, require no changes. For actions, restate the action and follow all safety and authorization rules.
5. Read the CLI result and report it to Daiego. Preserve relevant names, links, and evidence.

Do not first try to access the same service through the current session's MCP tools. Do not run `pi mcp login`, change MCP configuration, or ask Daiego to reconnect when the CLI may already have valid access. If the guarded process exits with status 70, recursive delegation was blocked. Status 75 means the 100-process budget was reached. Do not retry either failure automatically. Report the exact error instead.

Use the existing `pi` executable on the machine. Do not install another CLI or use an interactive `pi` session for a one-off request.

## DNS recovery

The runner preserves normal system DNS first. If a lookup returns `ENOTFOUND` or `EAI_AGAIN`, its Node preload can resolve only `chatgpt.com`, `openai.com`, `slack.com`, `gitlab.com`, and their subdomains through public DNS. It uses Cloudflare `1.1.1.1` and `1.0.0.1` with a bounded timeout. This sends those public hostnames to the fallback resolver; it never sends internal hostnames. TLS certificate verification remains enabled. The runner does not change system DNS, authentication, or MCP configuration.

Set `PI_CLI_DNS_RECOVERY=0` to disable this fallback. Set `PI_CLI_DNS_FALLBACK_SERVERS` to a comma-separated list of approved resolver IPs to use different servers. Existing `NODE_OPTIONS` are preserved.

A startup DNS failure does not prove that Slack authentication is broken. Do not ask the user to reconnect or repeatedly launch delegates. Check DNS and use the runner's recovery. Never automatically repeat a task that may already have sent a message. Read the thread and check whether the send succeeded first. Use the background tool for long-running delegates so a shell timeout does not discard their output.
