import { homedir } from "node:os";
import { join } from "node:path";
import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";

// pi-claude-cli reads this setting at every auth check and launch. Setting it on load keeps
// pi-personal, and the subagents it starts, on the personal Claude login instead of ~/.claude.
export function personalClaudeConfigDir(env: Record<string, string | undefined>, home: string): void {
  if (env.PI_CLAUDE_CLI_CONFIG_DIR?.trim()) return;
  env.PI_CLAUDE_CLI_CONFIG_DIR = join(home, ".claude-personal");
}

personalClaudeConfigDir(process.env, homedir());

export default function (_pi: ExtensionAPI): void {}
