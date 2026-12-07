import assert from "node:assert/strict";
import test from "node:test";

import { createAssistantMessageEventStream } from "@earendil-works/pi-ai";

import { MODEL_CANDIDATES } from "./_jev-auto-policy.ts";
import { createPocketJevAuto, resolvePiAiEntryForJiti } from "./jev-auto.ts";

function model(provider: string, id: string) {
  return {
    provider,
    id,
    api: provider,
    name: id,
    reasoning: true,
    input: ["text", "image"],
    cost: { input: 0, output: 0, cacheRead: 0, cacheWrite: 0 },
    contextWindow: 272_000,
    maxTokens: 128_000,
  };
}

test("resolves the real pi-ai entry when Pocket redirects the bare package", () => {
  const resolved: string[] = [];
  const entry = resolvePiAiEntryForJiti((specifier) => {
    resolved.push(specifier);
    if (specifier === "@earendil-works/pi-ai/models") {
      return "file:///opt/pi-ai/dist/models.js";
    }
    if (specifier === "@earendil-works/pi-ai") {
      return "file:///opt/pi-pocket/extension-pi-ai-compat.ts";
    }
    throw new Error(`Unexpected specifier: ${specifier}`);
  });

  assert.equal(entry, "/opt/pi-ai/dist/index.js");
  assert.deepEqual(resolved, ["@earendil-works/pi-ai/models"]);
});

function completedStream(chosen: ReturnType<typeof model>) {
  const stream = createAssistantMessageEventStream();
  const message = {
    role: "assistant" as const,
    content: [{ type: "text" as const, text: "done" }],
    api: chosen.api,
    provider: chosen.provider,
    model: chosen.id,
    usage: {
      input: 0,
      output: 0,
      cacheRead: 0,
      cacheWrite: 0,
      totalTokens: 0,
      cost: { input: 0, output: 0, cacheRead: 0, cacheWrite: 0, total: 0 },
    },
    stopReason: "stop" as const,
    timestamp: Date.now(),
  };
  stream.push({ type: "done", reason: "stop", message });
  stream.end(message);
  return stream;
}

test("offers only GPT-6 families without obsolete GPT-5.6 options", () => {
  assert.deepEqual(
    MODEL_CANDIDATES.map(({ provider, id }) => `${provider}/${id}`),
    [
      "openai-codex/gpt-6-luna",
      "openai-codex/gpt-6-sol",
      "openai-codex/gpt-6.1-terra",
      "openai-codex/gpt-6.1-sol",
    ],
  );
});

test("registers Auto (Jev), routes a task, and tells the matching Pocket session", async () => {
  const providerConfigs = new Map<string, any>();
  let runStarted: ((event: any) => void) | undefined;
  let classifyCalls = 0;
  const notices: Array<{ message: string; conversationId?: number }> = [];
  const disposers: Array<() => void> = [];
  const clients: Array<{ entry: string; access?: string }> = [];
  const events: Array<{ event: string; data: unknown }> = [];
  let routeHandler: ((request: any) => unknown) | undefined;
  const chosen = model("openai-codex", "gpt-6.1-terra");
  const claudeModel = model("pi-claude-cli", "claude-sonnet-5-5");
  const runtime = {
    getAvailable: async () => [
      model("openai-codex", "gpt-6-luna"),
      model("openai-codex", "gpt-6-sol"),
      chosen,
      model("openai-codex", "gpt-6.1-sol"),
      claudeModel,
    ],
    getAvailableOfType: async () => [{ provider: "typesafe", id: "jev-latest" }],
    classify: async () => {
      classifyCalls++;
      return {
        stopReason: "stop",
        answers: {
          model: {
            type: "choice",
            choice: classifyCalls === 1 ? "gpt_6_1_terra" : "gpt_6_sol",
            probabilities: {},
            confidence: 1,
          },
        },
      };
    },
    streamSimple: (physical: ReturnType<typeof model>) => completedStream(physical),
  };
  const host = {
    agentDir: "/tmp/pi-agent",
    registerModelProvider(provider: string, config: unknown) {
      providerConfigs.set(provider, config);
      return () => providerConfigs.delete(provider);
    },
    on(event: string, listener: (value: unknown) => void) {
      if (event === "run.started") runStarted = listener;
      return () => {};
    },
    notice(_level: string, message: string, conversationId?: number) {
      notices.push({ message, conversationId });
    },
  };
  const web = {
    client(entry: string, options: { access?: string }) {
      clients.push({ entry, ...options });
    },
    route(_method: string, path: string, handler: (request: any) => unknown) {
      assert.equal(path, "route/:conversation");
      routeHandler = handler;
    },
    send(event: string, data: unknown) {
      events.push({ event, data });
    },
    onDispose(dispose: () => void) {
      disposers.push(dispose);
    },
  };

  const extension = await createPocketJevAuto(host as never, web as never, {
    createRuntime: async () => runtime as never,
    registerClaudeCliProvider: async () => ({
      provider: {
        id: "pi-claude-cli",
        name: "pi-claude-cli",
        baseUrl: "pi-claude-cli",
        getModels: () => [claudeModel],
        streamSimple: runtime.streamSimple,
      },
    }),
  });

  const providerConfig = providerConfigs.get("jev");
  const claudeConfig = providerConfigs.get("pi-claude-cli");

  assert.equal(extension.name, "daiego-jev-auto");
  assert.equal(providerConfig.name, "Jev");
  assert.equal(providerConfig.models[0].id, "auto");
  assert.equal(claudeConfig.name, "pi-claude-cli");
  assert.equal(claudeConfig.apiKey, "unused");
  assert.equal(claudeConfig.authHeader, false);
  assert.equal(claudeConfig.models[0].id, "claude-sonnet-5-5");
  assert.equal(claudeConfig.models[0].provider, undefined);
  assert.deepEqual(clients, [{ entry: "jev-auto-client.js", access: "view" }]);
  assert.ok(routeHandler);

  runStarted?.({ conversationId: 42, session: 42 });
  const stream = providerConfig.streamSimple(
    model("jev", "auto"),
    { messages: [{ role: "user", content: [{ type: "text", text: "Review this UI flow." }] }] },
    { sessionId: "session-42", reasoning: "high" },
  );
  const result = await stream.result();

  assert.equal(result.provider, "openai-codex");
  assert.equal(result.model, "gpt-6.1-terra");
  assert.deepEqual(notices, [
    { message: "Jev chose GPT-6.1 Terra.", conversationId: 42 },
  ]);
  assert.deepEqual(events, [
    {
      event: "route",
      data: { conversationId: 42, label: "GPT-6.1 Terra" },
    },
  ]);
  assert.deepEqual(
    routeHandler?.({
      params: { conversation: "42" },
      sessions: () => [{ id: 42 }],
    }),
    { label: "GPT-6.1 Terra" },
  );
  assert.deepEqual(
    routeHandler?.({
      params: { conversation: "42" },
      sessions: () => [{ id: 7 }],
    }),
    { label: null },
  );

  const continuation = providerConfig.streamSimple(
    model("jev", "auto"),
    {
      messages: [
        { role: "system", content: "tools changed" },
        { role: "user", content: "Review this UI flow." },
        { role: "toolResult", toolName: "read", content: "output" },
      ],
    },
    { sessionId: "session-42", reasoning: "high" },
  );
  assert.equal((await continuation.result()).model, "gpt-6.1-terra");
  assert.equal(classifyCalls, 1);
  assert.equal(notices.length, 1);

  const nextTask = providerConfig.streamSimple(
    model("jev", "auto"),
    { messages: [{ role: "user", content: "Now redesign the routing layer." }] },
    { sessionId: "session-42", reasoning: "high" },
  );
  assert.equal((await nextTask.result()).model, "gpt-6.1-terra");
  assert.equal(classifyCalls, 1);
  assert.equal(notices.length, 1);
  assert.equal(events.length, 1);

  const resumed = providerConfig.streamSimple(
    model("jev", "auto"),
    { messages: [
      { role: "assistant", provider: "openai-codex", model: "gpt-6.1-terra", content: "Earlier work." },
      { role: "user", content: "Continue after reopening the session." },
    ] },
    { sessionId: "resumed-session-42", reasoning: "high" },
  );
  assert.equal((await resumed.result()).model, "gpt-6.1-terra");
  assert.equal(classifyCalls, 1);
  assert.ok(disposers.length >= 3);
});
