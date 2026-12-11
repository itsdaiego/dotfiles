import assert from "node:assert/strict";
import test from "node:test";

import { personalClaudeConfigDir } from "../../.pi/pi-personal/extensions/claude-personal-config.ts";

test("points the Claude CLI provider at the personal Claude home", () => {
  const env: Record<string, string | undefined> = {};
  personalClaudeConfigDir(env, "/Users/someone");
  assert.equal(env.PI_CLAUDE_CLI_CONFIG_DIR, "/Users/someone/.claude-personal");
});

test("keeps a config dir that the caller already chose", () => {
  const env: Record<string, string | undefined> = { PI_CLAUDE_CLI_CONFIG_DIR: "/elsewhere" };
  personalClaudeConfigDir(env, "/Users/someone");
  assert.equal(env.PI_CLAUDE_CLI_CONFIG_DIR, "/elsewhere");
});
