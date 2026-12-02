import { createHash } from "node:crypto";
import path from "node:path";
import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";

interface ProgramResumeReport {
  token: string;
  pid: number;
  time: number;
  argv: string[];
  cwd?: string;
}

interface ReporterDependencies {
  token?: string | null;
  env?: NodeJS.ProcessEnv;
  pid?: number;
  argv0?: string;
  now?: () => number;
  write?: (value: string) => void;
}

const TOKEN_KEY = Symbol.for("pi.rex.osc7577-token");

function encode(value: string): string {
  return Buffer.from(value, "utf8").toString("base64");
}

function takeOscToken(env: NodeJS.ProcessEnv): string | null {
  const globals = globalThis as typeof globalThis & { [TOKEN_KEY]?: string };
  const token = globals[TOKEN_KEY] ?? env.OSC7577_TOKEN;
  if (!token) return null;

  globals[TOKEN_KEY] = token;
  if (env === process.env) {
    delete process.env.OSC7577_TOKEN;
  }
  return token;
}

export function choosePiCommand(_argv0: string): string {
  return "pi";
}

export function buildProgramResumeSequence(report: ProgramResumeReport): string {
  const pairs = [
    `pid=${report.pid}`,
    `time=${report.time}`,
    `argv=${report.argv.map(encode).join(",")}`,
  ];
  if (report.cwd) pairs.push(`cwd=${encode(report.cwd)}`);

  const body = pairs.join(":");
  const mac = createHash("sha256")
    .update(`${body}:${report.token}`, "utf8")
    .digest("hex");
  return `\x1b]7577;${body}:mac=${mac}\x1b\\`;
}

/** Tell Rex how to reopen the active Pi conversation after its server restarts. */
export default function rexProgramResume(
  pi: ExtensionAPI,
  dependencies: ReporterDependencies = {},
): void {
  const env = dependencies.env ?? process.env;
  const token = dependencies.token === undefined
    ? takeOscToken(env)
    : dependencies.token;
  if (!token) return;

  const pid = dependencies.pid ?? process.pid;
  const command = choosePiCommand(dependencies.argv0 ?? process.argv0);
  const now = dependencies.now ?? (() => Math.floor(Date.now() / 1000));
  const write = dependencies.write ?? ((value: string) => process.stderr.write(value));

  pi.on("session_start", (_event, ctx) => {
    if (ctx.mode !== "tui") return;

    const sessionFile = ctx.sessionManager.getSessionFile();
    if (!sessionFile || !path.isAbsolute(sessionFile)) return;

    write(buildProgramResumeSequence({
      token,
      pid,
      time: now(),
      argv: [command, "--session", sessionFile],
      cwd: path.isAbsolute(ctx.cwd) ? ctx.cwd : undefined,
    }));
  });
}
