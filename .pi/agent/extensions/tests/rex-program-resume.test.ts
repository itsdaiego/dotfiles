import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { readFile } from "node:fs/promises";
import test from "node:test";

import rexProgramResume, {
  buildProgramResumeSequence,
  choosePiCommand,
} from "../rex-program-resume.ts";

const TOKEN = "0123456789abcdefghijklmnopqrstuv";

test("builds an authenticated OSC 7577 report for the current session file", () => {
  const sequence = buildProgramResumeSequence({
    token: TOKEN,
    pid: 74877,
    time: 1795543200,
    argv: ["pi", "--session", "/Users/test/.pi/agent/sessions/session.jsonl"],
    cwd: "/Users/test/project",
  });

  const match = sequence.match(/^\x1b\]7577;(.*):mac=([0-9a-f]{64})\x1b\\$/);
  assert.ok(match);

  const [, body, mac] = match;
  assert.equal(
    mac,
    createHash("sha256").update(`${body}:${TOKEN}`, "utf8").digest("hex"),
  );

  const values = Object.fromEntries(body.split(":").map((pair) => {
    const separator = pair.indexOf("=");
    return [pair.slice(0, separator), pair.slice(separator + 1)];
  }));
  assert.equal(values.pid, "74877");
  assert.equal(values.time, "1795543200");
  assert.deepEqual(
    values.argv.split(",").map((value) => Buffer.from(value, "base64").toString("utf8")),
    ["pi", "--session", "/Users/test/.pi/agent/sessions/session.jsonl"],
  );
  assert.equal(Buffer.from(values.cwd, "base64").toString("utf8"), "/Users/test/project");
});

test("uses the executable Pi command rather than a shell alias", () => {
  assert.equal(choosePiCommand("pi"), "pi");
  assert.equal(choosePiCommand("pi-work"), "pi");
  assert.equal(choosePiCommand("pi-personal"), "pi");
  assert.equal(choosePiCommand("node"), "pi");
});

test("reports resumable interactive sessions when Rex exposes a token", async () => {
  const handlers = new Map<string, Function>();
  const output: string[] = [];
  const pi = {
    on(event: string, handler: Function) {
      handlers.set(event, handler);
    },
  };

  rexProgramResume(pi as never, {
    env: { OSC7577_TOKEN: TOKEN },
    pid: 4242,
    argv0: "pi-work",
    now: () => 1795543200,
    write: (value) => output.push(value),
  });

  await handlers.get("session_start")?.(
    { reason: "startup" },
    {
      mode: "tui",
      cwd: "/Users/test/project",
      sessionManager: {
        getSessionFile: () => "/Users/test/.pi/agent/sessions/session.jsonl",
      },
    },
  );

  assert.equal(output.length, 1);
  assert.match(output[0], /7577;/);
  assert.equal(
    Buffer.from(output[0].match(/argv=([^:]+)/)?.[1].split(",")[0] ?? "", "base64").toString("utf8"),
    "pi",
  );
});

test("Rex trusts files from the shared Pi session directory", async () => {
  const config = await readFile(new URL("../../../../.config/rex/init.lua", import.meta.url), "utf8");

  assert.match(config, /resume\.trust\.pi-session-file/);
  assert.match(config, /~\/\.pi\/agent\/sessions/);
});

test("does not report outside an interactive Rex terminal", async () => {
  const handlers = new Map<string, Function>();
  const output: string[] = [];
  const pi = {
    on(event: string, handler: Function) {
      handlers.set(event, handler);
    },
  };

  rexProgramResume(pi as never, {
    token: null,
    env: {},
    pid: 4242,
    argv0: "pi",
    now: () => 1795543200,
    write: (value) => output.push(value),
  });

  await handlers.get("session_start")?.(
    { reason: "startup" },
    {
      mode: "tui",
      cwd: "/Users/test/project",
      sessionManager: {
        getSessionFile: () => "/Users/test/.pi/agent/sessions/session.jsonl",
      },
    },
  );

  assert.deepEqual(output, []);
});
