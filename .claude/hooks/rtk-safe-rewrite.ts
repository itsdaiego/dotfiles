// Claude Code PreToolUse hook that wraps `rtk hook claude`.
//
// rtk rewrites `rg` and `grep` into `rtk grep` but keeps their flags. rtk grep misreads most
// of those flags and single-file searches, and returns errors such as "Is a directory" or
// garbled output. Pi's rtk extension skips those commands; this hook applies the same checks
// for Claude Code. A skipped command gets no hook output, so Claude runs it unchanged.
// Every other call is passed to rtk with its original input.
//
// The checks are imported from the Pi extension so both harnesses stay in sync. Node resolves
// the symlink in ~/.claude/hooks to this file in the dotfiles repo, so the relative import works.

import { spawnSync } from "node:child_process"
import { readFileSync, statSync } from "node:fs"
import { hasUnsafeSearchFlags, searchesSingleFile } from "../../.pi/agent/extensions/rtk.ts"

type HookInput = { tool_name?: unknown; tool_input?: { command?: unknown }; cwd?: unknown }

function readStdin(): string {
  try {
    return readFileSync(0, "utf8")
  } catch {
    return ""
  }
}

function isRegularFile(path: string): boolean {
  try {
    return statSync(path).isFile()
  } catch {
    return false
  }
}

function shouldSkip(raw: string): boolean {
  let input: HookInput
  try {
    input = JSON.parse(raw)
  } catch {
    return false
  }
  const command = input.tool_input?.command
  if (input.tool_name !== "Bash" || typeof command !== "string") return false
  const cwd = typeof input.cwd === "string" ? input.cwd : process.cwd()
  return hasUnsafeSearchFlags(command) || searchesSingleFile(command, cwd, isRegularFile)
}

const raw = readStdin()
if (!shouldSkip(raw)) {
  const result = spawnSync(process.env.RTK_HOOK_BIN ?? "rtk", ["hook", "claude"], { input: raw, encoding: "utf8" })
  // Fail open: if rtk is missing or fails, Claude runs the command unchanged.
  if (result.status === 0 && result.stdout) process.stdout.write(result.stdout)
}
process.exit(0)
