/** Rewrite supported Pi Pocket shell commands through RTK to reduce tool output. */
import { execFile } from "node:child_process";
import { promisify } from "node:util";
import { defineExtension, hook, ToolTask } from "@earendil-works/pi-durable";

const execFileAsync = promisify(execFile);
const RTK_PATH = `${process.env.HOME ?? ""}/.local/bin/rtk`;
const REWRITE_TIMEOUT_MS = 2_000;

/** Ask RTK to rewrite a command. Unsupported commands and RTK failures pass through unchanged. */
export async function rewriteCommand(command: string): Promise<string | undefined> {
    if (process.env.RTK_DISABLED === "1" || command.trimStart().startsWith("rtk ")) return undefined;

    try {
        const { stdout } = await execFileAsync(RTK_PATH, ["rewrite", command], {
            encoding: "utf8",
            timeout: REWRITE_TIMEOUT_MS,
            maxBuffer: 1024 * 1024,
        });
        const rewritten = stdout.trim();
        return rewritten && rewritten !== command ? rewritten : undefined;
    } catch (error) {
        const result = error as NodeJS.ErrnoException & { code?: number | string; stdout?: string };
        if (result.code !== 3) return undefined;
        const rewritten = result.stdout?.trim();
        return rewritten && rewritten !== command ? rewritten : undefined;
    }
}

export default function createRtkPocket() {
    return defineExtension({
        name: "rtk-pocket",
        hooks: [
            hook(ToolTask, {
                beforeTool: async (call) => {
                    if (call.name !== "bash") return undefined;
                    const args = call.arguments as { command?: unknown };
                    if (typeof args.command !== "string" || args.command.trim() === "") return undefined;

                    const command = await rewriteCommand(args.command);
                    return command ? { arguments: { ...args, command } } : undefined;
                },
            }),
        ],
    });
}
