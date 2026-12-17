// RTK Pi extension — rewrites bash commands to use rtk for token savings.
// Requires: rtk >= 0.23.0 in PATH.
//
// This is a thin delegating extension: all rewrite logic lives in `rtk rewrite`,
// which is the single source of truth (src/discover/registry.rs).
// To add or change rewrite rules, edit the Rust registry — not this file.
//
// One local exception: `rtk rewrite` turns `rg`/`grep` into `rtk grep` but keeps their flags.
// `rtk grep` reads some of those flags as its own options (`-c`, `-v`, `-l`) and, when parsing
// fails, falls back to a plain non-recursive `grep`. Searches like `rg -l x dir` then print
// "Is a directory" or a wrong result. hasUnsafeSearchFlags keeps such commands unchanged.
// `rtk grep` also misreads a search of a single file: rg prints no file name there, so rtk
// shows each line number as a file and drops the matched text. searchesSingleFile catches that.
//
// Exit code contract for `rtk rewrite`:
//   0 + stdout  Rewrite found → mutate command
//   1           No RTK equivalent → pass through unchanged
//   3 + stdout  Rewrite (advisory) → mutate command

import type { ExtensionAPI } from "@earendil-works/pi-coding-agent"
import { statSync } from "node:fs"
import { homedir } from "node:os"
import { resolve } from "node:path"

const REWRITE_TIMEOUT_MS = 2_000
const MIN_SUPPORTED_RTK_MINOR = 23

// Parse "X.Y.Z" semver, return [major, minor, patch] or null.
function parseSemver(raw: string): [number, number, number] | null {
  const m = raw.trim().match(/(\d+)\.(\d+)\.(\d+)/)
  if (!m) return null
  return [parseInt(m[1], 10), parseInt(m[2], 10), parseInt(m[3], 10)]
}

const SEARCH_COMMANDS = new Set(["rg", "grep", "egrep", "fgrep"])
// Flags verified to mean the same thing for `rtk grep` 0.37 as for rg and grep.
const SAFE_SEARCH_FLAGS = new Set(["-n", "--line-number"])
const SAFE_SEARCH_FLAGS_WITH_VALUE = new Set(["-t"])
const SEPARATORS = new Set(["|", "||", "&&", ";", "&", "\n"])

type Word = { text: string; quoted: boolean }

// A small shell tokenizer: enough to find command words and flags, not a full parser.
function tokenize(command: string): Word[] {
  const words: Word[] = []
  let text = ""
  let quoted = false
  let started = false
  const flush = () => {
    if (started) words.push({ text, quoted })
    text = ""
    quoted = false
    started = false
  }
  for (let index = 0; index < command.length; index++) {
    const char = command[index]
    if (char === "'" || char === '"') {
      const end = command.indexOf(char, index + 1)
      const stop = end === -1 ? command.length : end
      text += command.slice(index + 1, stop)
      quoted = true
      started = true
      index = stop
    } else if (char === "\\" && index + 1 < command.length) {
      text += command[++index]
      started = true
    } else if (char === "|" || char === "&" || char === ";" || char === "\n") {
      flush()
      const pair = command.slice(index, index + 2)
      const separator = pair === "||" || pair === "&&" ? pair : char
      words.push({ text: separator, quoted: false })
      index += separator.length - 1
    } else if (char === " " || char === "\t") {
      flush()
    } else {
      text += char
      started = true
    }
  }
  flush()
  return words
}

type Segment = { name: string; args: Word[] }

// Splits a command line into simple commands, dropping leading VAR=value assignments.
function segments(command: string): Segment[] {
  const words = tokenize(command)
  const result: Segment[] = []
  let index = 0
  while (index < words.length) {
    let end = index
    while (end < words.length && !(SEPARATORS.has(words[end].text) && !words[end].quoted)) end++
    let start = index
    while (start < end && !words[start].quoted && /^[A-Za-z_][A-Za-z0-9_]*=/.test(words[start].text)) start++
    if (start < end && !words[start].quoted) {
      result.push({ name: words[start].text.split("/").pop() ?? "", args: words.slice(start + 1, end) })
    }
    index = end + 1
  }
  return result
}

function isOption(word: Word): boolean {
  return !word.quoted && word.text.startsWith("-") && word.text !== "-"
}

export function hasUnsafeSearchFlags(command: string): boolean {
  for (const { name, args } of segments(command)) {
    if (!SEARCH_COMMANDS.has(name)) continue
    for (let position = 0; position < args.length; position++) {
      const word = args[position]
      if (!isOption(word)) continue
      if (word.text === "--") break
      if (SAFE_SEARCH_FLAGS.has(word.text)) continue
      if (SAFE_SEARCH_FLAGS_WITH_VALUE.has(word.text)) {
        position++
        continue
      }
      return true
    }
  }
  return false
}

function expandHome(path: string, home: string): string {
  return path === "~" || path.startsWith("~/") ? home + path.slice(1) : path
}

export function searchesSingleFile(
  command: string,
  cwd: string,
  isFile: (path: string) => boolean,
  home: string = homedir(),
): boolean {
  let directory = cwd
  for (const { name, args } of segments(command)) {
    if (name === "cd") {
      const target = args.find((word) => !isOption(word))
      directory = resolve(directory, expandHome(target?.text ?? home, home))
      continue
    }
    if (!SEARCH_COMMANDS.has(name)) continue
    const positional: Word[] = []
    for (let position = 0; position < args.length; position++) {
      const word = args[position]
      if (isOption(word)) {
        if (SAFE_SEARCH_FLAGS_WITH_VALUE.has(word.text)) position++
        continue
      }
      positional.push(word)
    }
    for (const path of positional.slice(1)) {
      // An unquoted glob expands to a list of files before the search runs.
      if (!path.quoted && /[*?[]/.test(path.text)) return true
      if (isFile(resolve(directory, expandHome(path.text, home)))) return true
    }
  }
  return false
}

function isRegularFile(path: string): boolean {
  try {
    return statSync(path).isFile()
  } catch {
    return false
  }
}

// Calls `rtk rewrite`; returns the rewritten command or null (pass through).
async function rewriteCommand(
  pi: ExtensionAPI,
  cmd: string,
  signal?: AbortSignal
): Promise<string | null> {
  const result = await pi.exec("rtk", ["rewrite", cmd], {
    timeout: REWRITE_TIMEOUT_MS,
    signal,
  })
  if (result.killed) return null
  if (result.code !== 0 && result.code !== 3) return null
  return result.stdout.trim() || null
}

export default async function (pi: ExtensionAPI) {
  // Probe rtk version at load time; disables extension if missing or too old.
  const ver = await pi.exec("rtk", ["--version"], { timeout: REWRITE_TIMEOUT_MS })
  if (ver.code !== 0) {
    console.warn("[rtk] rtk binary not found in PATH — extension disabled")
    return
  }

  // Warn and bail if rtk predates 0.23.0 (when `rtk rewrite` was introduced).
  const parsed = parseSemver(ver.stdout.replace(/^rtk\s+/, ""))
  if (parsed) {
    const [major, minor] = parsed
    if (major === 0 && minor < MIN_SUPPORTED_RTK_MINOR) {
      console.warn(`[rtk] rtk ${ver.stdout.trim()} is too old (need >= 0.23.0) — extension disabled`)
      return
    }
  }

  pi.on("tool_call", async (event, ctx) => {
    try {
      if (event.toolName !== "bash") return

      const cmd = (event.input as { command?: unknown }).command
      if (typeof cmd !== "string" || cmd.trim() === "") return

      if (cmd.startsWith("rtk ")) return
      if (process.env.RTK_DISABLED === "1") return
      if (hasUnsafeSearchFlags(cmd)) return
      if (searchesSingleFile(cmd, ctx.cwd ?? process.cwd(), isRegularFile)) return

      // Delegate to RTK.
      const rewritten = await rewriteCommand(pi, cmd, ctx.signal)
      if (rewritten && rewritten !== cmd) {
        ;(event.input as { command: string }).command = rewritten
      }
    } catch (err) {
      // Fail open: never block execution on an unexpected error.
      console.warn("[rtk] unexpected error in tool_call handler; passing through command", err)
      return
    }
  })
}
