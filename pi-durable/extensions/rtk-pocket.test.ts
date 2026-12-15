import assert from "node:assert/strict";
import { test } from "node:test";
import createRtkPocket, { rewriteCommand } from "./rtk-pocket.ts";

test("rewrites supported commands through RTK", async () => {
    assert.equal(await rewriteCommand("git status --short"), "rtk git status --short");
});

test("leaves unsupported commands unchanged", async () => {
    assert.equal(await rewriteCommand('echo "Hello world"'), undefined);
});

test("rewrites supported bash tool calls", async () => {
    const extension = createRtkPocket();
    const beforeTool = extension.hooks[0].handlers.beforeTool;
    assert.ok(beforeTool);

    const result = await beforeTool(
        { name: "bash", arguments: { command: "git status --short" } } as never,
        {} as never,
        {} as never,
    );

    assert.deepEqual(result, { arguments: { command: "rtk git status --short" } });
});
