import assert from "node:assert/strict"
import { spawnSync } from "node:child_process"
import { chmodSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs"
import { tmpdir } from "node:os"
import { join, resolve } from "node:path"
import { after, test } from "node:test"

const HOOK = resolve(import.meta.dirname, "../../.claude/hooks/rtk-safe-rewrite.ts")
const workdir = mkdtempSync(join(tmpdir(), "claude-rtk-hook-"))
after(() => rmSync(workdir, { recursive: true, force: true }))

// Stands in for `rtk hook claude`: records that it ran and echoes a rewrite.
const fakeRtk = join(workdir, "rtk")
writeFileSync(
  fakeRtk,
  `#!/bin/sh\n[ "$1 $2" = "hook claude" ] || exit 9\ncat > "${workdir}/rtk-stdin"\nprintf '{"rewritten":true}'\n`,
)
chmodSync(fakeRtk, 0o755)
mkdtempSync(join(workdir, "dir-"))
writeFileSync(join(workdir, "file.txt"), "x\n")

function runHook(input: object, env: Record<string, string> = {}) {
  rmSync(join(workdir, "rtk-stdin"), { force: true })
  const result = spawnSync(process.execPath, ["--experimental-strip-types", HOOK], {
    input: JSON.stringify(input),
    encoding: "utf8",
    env: { ...process.env, RTK_HOOK_BIN: fakeRtk, ...env },
  })
  let forwarded: string | null = null
  try {
    forwarded = readFileSync(join(workdir, "rtk-stdin"), "utf8")
  } catch {}
  return { status: result.status, stdout: result.stdout, stderr: result.stderr, forwarded }
}

const bash = (command: string) => ({
  hook_event_name: "PreToolUse",
  tool_name: "Bash",
  tool_input: { command },
  cwd: workdir,
})

test("leaves searches that rtk grep would break unchanged", () => {
  for (const command of ["rg -ln needle .", "grep -rn needle .", "rg -n needle file.txt", "cd . && rg needle file.txt"]) {
    const result = runHook(bash(command))
    assert.equal(result.status, 0, command)
    assert.equal(result.stdout, "", command)
    assert.equal(result.forwarded, null, command)
  }
})

test("hands every other command to rtk with the original hook input", () => {
  const input = bash("rg -n needle .")
  const result = runHook(input)
  assert.equal(result.status, 0)
  assert.equal(result.stdout, '{"rewritten":true}')
  assert.deepEqual(JSON.parse(result.forwarded ?? "null"), input)

  assert.equal(runHook(bash("git status")).stdout, '{"rewritten":true}')
})

test("passes non-Bash and unreadable input to rtk instead of guessing", () => {
  assert.equal(runHook({ hook_event_name: "PreToolUse", tool_name: "Read", tool_input: {} }).stdout, '{"rewritten":true}')
  const garbled = spawnSync(process.execPath, ["--experimental-strip-types", HOOK], {
    input: "not json",
    encoding: "utf8",
    env: { ...process.env, RTK_HOOK_BIN: fakeRtk },
  })
  assert.equal(garbled.status, 0)
  assert.equal(garbled.stdout, '{"rewritten":true}')
})

test("fails open when rtk is missing", () => {
  const result = runHook(bash("git status"), { RTK_HOOK_BIN: join(workdir, "missing-rtk") })
  assert.equal(result.status, 0)
  assert.equal(result.stdout, "")
})

test("Claude settings call the hook through a shim that rtk recognizes", () => {
  // rtk only treats Claude's Bash hook as installed when the command is `rtk hook claude`
  // or names rtk-rewrite.sh. Otherwise it prints "No hook installed" into tool output.
  const settings = JSON.parse(readFileSync(resolve(import.meta.dirname, "../../.claude/settings.json"), "utf8"))
  const bashHooks = settings.hooks.PreToolUse.filter((entry: { matcher: string }) => entry.matcher === "Bash")
  const commands = bashHooks.flatMap((entry: { hooks: Array<{ command: string }> }) => entry.hooks.map((hook) => hook.command))
  assert.deepEqual(commands, ['sh "$HOME/.claude/hooks/rtk-rewrite.sh"'])

  const shim = resolve(import.meta.dirname, "../../.claude/hooks/rtk-rewrite.sh")
  const run = (command: string) => {
    rmSync(join(workdir, "rtk-stdin"), { force: true })
    return spawnSync("sh", [shim], {
      input: JSON.stringify(bash(command)),
      encoding: "utf8",
      env: { ...process.env, RTK_HOOK_BIN: fakeRtk },
    })
  }
  assert.equal(run("rg -ln needle .").stdout, "")
  assert.equal(run("git status").stdout, '{"rewritten":true}')
})
