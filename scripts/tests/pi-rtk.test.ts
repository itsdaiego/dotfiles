import assert from "node:assert/strict"
import { test } from "node:test"
import registerRtk, { hasUnsafeSearchFlags, searchesSingleFile } from "../../.pi/agent/extensions/rtk.ts"

test("keeps rtk compaction for searches rtk grep understands", () => {
  for (const command of [
    "rg piece_blunder backend/app",
    "rg -n piece_blunder backend/app backend/tests | head -50",
    "cd /repo && rg -n 'piece blunder' backend",
    "rg -t py piece_blunder backend",
    "grep -n TODO src/main.rs",
    "ls -la && git status",
  ]) {
    assert.equal(hasUnsafeSearchFlags(command), false, command)
  }
})

test("refuses rewrites that would break or silently change a search", () => {
  // rtk grep parses these flags as its own options or fails and falls back to a
  // non-recursive grep, which prints "Is a directory" or the wrong result.
  for (const command of [
    "rg -ln piece_blunder backend/app",
    "rg -l piece_blunder backend/app",
    "rg --files-with-matches piece_blunder backend",
    "rg -c piece_blunder backend",
    "rg -v piece_blunder backend",
    "rg -i piece_blunder backend",
    "rg -A 2 piece_blunder backend",
    "rg -g '*.py' piece_blunder backend",
    "rg --type py piece_blunder backend",
    "grep -rn TODO src",
    "grep -c TODO src/main.rs",
    "cd /repo && rg -n x a; echo ---; rg -ln x b",
    "FOO=1 /opt/homebrew/bin/rg -i x .",
    "ls | grep -v test",
  ]) {
    assert.equal(hasUnsafeSearchFlags(command), true, command)
  }
})

test("flags inside quoted patterns are not mistaken for options", () => {
  assert.equal(hasUnsafeSearchFlags(`rg -n "use -l here" src`), false)
  assert.equal(hasUnsafeSearchFlags(`echo "rg -l x" && ls`), false)
})

test("refuses rewrites of searches that target a single file", () => {
  // rtk grep misreads rg's single-file output: line numbers become file names and the
  // matched text is dropped. Directory searches keep their file names and are fine.
  const files = new Set(["/repo/backend/registry.py", "/repo/README.md", "/home/me/notes.txt"])
  const isFile = (path: string) => files.has(path)
  const check = (command: string) => searchesSingleFile(command, "/repo", isFile, "/home/me")

  assert.equal(check("rg -n piece_blunder backend/registry.py"), true)
  assert.equal(check("cd backend && rg piece_blunder registry.py | head"), true)
  assert.equal(check("cd /repo && grep -n x README.md"), true)
  assert.equal(check("rg x ~/notes.txt"), true)
  assert.equal(check("rg -n x 'backend/*.py'"), false)
  assert.equal(check("rg -n x backend/*.py"), true)
  assert.equal(check("rg -n piece_blunder backend"), false)
  assert.equal(check("rg -n piece_blunder"), false)
  assert.equal(check("rg -t py registry.py backend"), false)
  assert.equal(check("cat backend/registry.py"), false)
})

type Handler = (event: unknown, context: unknown) => unknown

async function createHarness(rewrite: string) {
  // The extension skips every rewrite when RTK_DISABLED=1, which an agent shell may set.
  delete process.env.RTK_DISABLED
  const handlers = new Map<string, Handler>()
  const execs: string[][] = []
  const pi = {
    on(name: string, handler: Handler) {
      handlers.set(name, handler)
    },
    async exec(binary: string, args: string[]) {
      execs.push([binary, ...args])
      if (args[0] === "--version") return { code: 0, stdout: "rtk 0.37.2", killed: false }
      return { code: 3, stdout: rewrite, killed: false }
    },
  }
  await registerRtk(pi as never)
  const run = async (command: string) => {
    const event = { type: "tool_call", toolName: "bash", input: { command } }
    await handlers.get("tool_call")!(event, { signal: undefined, cwd: import.meta.dirname })
    return event.input.command
  }
  return { run, execs }
}

test("passes unsafe searches through unchanged without asking rtk", async () => {
  const { run, execs } = await createHarness("rtk grep -ln piece_blunder backend/app")
  assert.equal(await run("rg -ln piece_blunder backend/app"), "rg -ln piece_blunder backend/app")
  assert.equal(execs.filter((args) => args[1] === "rewrite").length, 0)
})

test("still rewrites safe commands through rtk", async () => {
  const { run } = await createHarness("rtk grep -n piece_blunder backend/app")
  assert.equal(await run("rg -n piece_blunder backend/app"), "rtk grep -n piece_blunder backend/app")
})

test("passes single-file searches through unchanged", async () => {
  const { run, execs } = await createHarness("rtk grep -n x pi-rtk.test.ts")
  assert.equal(await run("rg -n x pi-rtk.test.ts"), "rg -n x pi-rtk.test.ts")
  assert.equal(execs.filter((args) => args[1] === "rewrite").length, 0)
})
