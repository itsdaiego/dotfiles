import assert from "node:assert/strict"
import { test } from "node:test"
import registerLoopGuard, {
  LoopGuard,
  callFingerprint,
  type LoopGuardPolicy,
} from "../../.pi/pi-personal/extensions/zz-loop-guard.ts"

const DEFAULT_POLICY: LoopGuardPolicy = { maxIdenticalCalls: 2, maxBlockedCalls: 3, toolCallBudget: null }
const STRICT_POLICY: LoopGuardPolicy = { maxIdenticalCalls: 1, maxBlockedCalls: 2, toolCallBudget: 40 }
const LOOPED_COMMAND = "cd /repo && sed -n '1,12p' worker-game-analysis/tests/analysis_contract.rs"

test("fingerprints ignore key order and surrounding whitespace", () => {
  assert.equal(
    callFingerprint("read", { path: " a.ts ", limit: 5 }),
    callFingerprint("read", { limit: 5, path: "a.ts" }),
  )
  assert.notEqual(callFingerprint("read", { path: "a.ts" }), callFingerprint("read", { path: "b.ts" }))
})

test("stops a replay of the 152-call identical bash loop within five calls", () => {
  const guard = new LoopGuard()
  const actions: string[] = []

  for (let index = 0; index < 152; index++) {
    const decision = guard.decide("bash", { command: LOOPED_COMMAND }, DEFAULT_POLICY)
    actions.push(decision.action)
    if (decision.action === "stop") break
  }

  assert.deepEqual(actions, ["allow", "allow", "block", "block", "stop"])
})

test("a strict policy blocks the first exact repeat", () => {
  const guard = new LoopGuard()
  assert.equal(guard.decide("bash", { command: "ls" }, STRICT_POLICY).action, "allow")
  assert.equal(guard.decide("bash", { command: "ls" }, STRICT_POLICY).action, "block")
  assert.equal(guard.decide("bash", { command: "ls" }, STRICT_POLICY).action, "stop")
})

test("different calls are never treated as a loop", () => {
  const guard = new LoopGuard()
  for (let index = 0; index < 100; index++) {
    assert.equal(guard.decide("read", { path: `file-${index}.ts` }, DEFAULT_POLICY).action, "allow")
  }
})

test("polling tools may repeat the same call while waiting", () => {
  const guard = new LoopGuard()
  for (let index = 0; index < 50; index++) {
    assert.equal(guard.decide("bg_wait", { all: true }, STRICT_POLICY).action, "allow")
  }
})

test("an edit or write lets the agent re-run earlier checks", () => {
  const guard = new LoopGuard()
  guard.decide("bash", { command: "make test" }, DEFAULT_POLICY)
  guard.decide("bash", { command: "make test" }, DEFAULT_POLICY)
  assert.equal(guard.decide("edit", { path: "a.ts", edits: [] }, DEFAULT_POLICY).action, "allow")
  assert.equal(guard.decide("bash", { command: "make test" }, DEFAULT_POLICY).action, "allow")
})

test("a strict tool-call budget blocks, then stops, a long silent run", () => {
  const guard = new LoopGuard()
  for (let index = 0; index < 40; index++) {
    assert.equal(guard.decide("read", { path: `file-${index}.ts` }, STRICT_POLICY).action, "allow")
  }
  const blocked = guard.decide("read", { path: "file-40.ts" }, STRICT_POLICY)
  assert.equal(blocked.action, "block")
  assert.match(blocked.reason ?? "", /budget/)
  assert.equal(guard.decide("read", { path: "file-41.ts" }, STRICT_POLICY).action, "stop")
})

test("reset starts a fresh count for the next user prompt", () => {
  const guard = new LoopGuard()
  guard.decide("bash", { command: "ls" }, STRICT_POLICY)
  guard.reset()
  assert.equal(guard.decide("bash", { command: "ls" }, STRICT_POLICY).action, "allow")
})

type Handler = (event: unknown, context: unknown) => unknown

function createHarness(provider = "qwen4-tailnet") {
  const handlers = new Map<string, Handler[]>()
  const sent: Array<{ message: { content: string }; options: unknown }> = []
  const notices: string[] = []
  const pi = {
    on(name: string, handler: Handler) {
      handlers.set(name, [...(handlers.get(name) ?? []), handler])
    },
    sendMessage(message: { content: string }, options: unknown) {
      sent.push({ message, options })
    },
  }
  const ctx = {
    model: { provider, id: "model" },
    ui: { notify: (message: string) => notices.push(message) },
  }
  registerLoopGuard(pi as never, { env: {} })
  const emit = async (name: string, event: unknown) => {
    let result: unknown
    for (const handler of handlers.get(name) ?? []) result = await handler(event, ctx)
    return result
  }
  return { emit, sent, notices }
}

const bashCall = { toolName: "bash", input: { command: LOOPED_COMMAND } }

test("the extension terminates the loop and asks once for a final answer without tools", async () => {
  const { emit, sent, notices } = createHarness()
  await emit("before_agent_start", { messageType: "user", prompt: "find blunder gaps" })

  assert.equal(await emit("tool_call", bashCall), undefined)
  const blocked = (await emit("tool_call", bashCall)) as { block: boolean; terminate?: boolean }
  assert.equal(blocked.block, true)
  assert.equal(blocked.terminate, undefined)
  const stopped = (await emit("tool_call", bashCall)) as { block: boolean; terminate?: boolean }
  assert.deepEqual([stopped.block, stopped.terminate], [true, true])
  assert.equal(notices.length, 1)

  await emit("agent_settled", {})
  await emit("agent_settled", {})
  assert.equal(sent.length, 1)
  assert.match(sent[0].message.content, /without calling tools/)
  assert.deepEqual(sent[0].options, { triggerTurn: true })

  await emit("before_agent_start", { messageType: "custom" })
  const wrapUpCall = (await emit("tool_call", { toolName: "read", input: { path: "new.ts" } })) as {
    terminate?: boolean
  }
  assert.equal(wrapUpCall.terminate, true)

  await emit("before_agent_start", { messageType: "user", prompt: "next question" })
  assert.equal(await emit("tool_call", bashCall), undefined)
})

test("other providers get the default policy with no tool-call budget", async () => {
  const { emit } = createHarness("anthropic")
  await emit("before_agent_start", { messageType: "user", prompt: "big task" })
  for (let index = 0; index < 200; index++) {
    assert.equal(await emit("tool_call", { toolName: "read", input: { path: `f${index}` } }), undefined)
  }
  assert.equal(await emit("tool_call", bashCall), undefined)
  assert.equal(await emit("tool_call", bashCall), undefined)
  assert.equal(((await emit("tool_call", bashCall)) as { block: boolean }).block, true)
})

function createPayloadHarness(provider: string, env: Record<string, string | undefined> = {}) {
  const handlers = new Map<string, Handler[]>()
  const pi = {
    on(name: string, handler: Handler) {
      handlers.set(name, [...(handlers.get(name) ?? []), handler])
    },
    sendMessage() {},
  }
  const ctx = { model: { provider, id: "model" }, ui: { notify() {} } }
  registerLoopGuard(pi as never, { env })
  const emit = async (name: string, event: unknown) => {
    let result: unknown
    for (const handler of handlers.get(name) ?? []) result = await handler(event, ctx)
    return result
  }
  return { emit }
}

const payload = () => ({ model: "qwen4-a3b-local", messages: [], max_tokens: 8192 })

test("caps per-turn thinking for strict providers so a model that has the answer stops deliberating", async () => {
  const { emit } = createPayloadHarness("qwen4-tailnet")
  await emit("before_agent_start", { messageType: "user", prompt: "find blunder gaps" })
  const result = (await emit("before_provider_request", { payload: payload() })) as Record<string, unknown>
  assert.equal(result.thinking_budget_tokens, 1024)
  assert.equal(result.max_tokens, 8192)
})

test("uses a tighter thinking cap for the forced wrap-up answer", async () => {
  const { emit } = createPayloadHarness("qwen4-tailnet")
  await emit("before_agent_start", { messageType: "user", prompt: "find blunder gaps" })
  await emit("tool_call", bashCall)
  await emit("tool_call", bashCall)
  await emit("tool_call", bashCall)
  await emit("agent_settled", {})
  await emit("before_agent_start", { messageType: "custom" })
  const result = (await emit("before_provider_request", { payload: payload() })) as Record<string, unknown>
  assert.equal(result.thinking_budget_tokens, 256)
})

test("leaves other providers' payloads untouched", async () => {
  const { emit } = createPayloadHarness("anthropic")
  assert.equal(await emit("before_provider_request", { payload: payload() }), undefined)
})

test("the thinking cap can be tuned or turned off from the environment", async () => {
  const tuned = createPayloadHarness("qwen4-tailnet", { PI_LOOP_GUARD_THINKING_BUDGET: "2048" })
  const tunedResult = (await tuned.emit("before_provider_request", { payload: payload() })) as Record<string, unknown>
  assert.equal(tunedResult.thinking_budget_tokens, 2048)

  const off = createPayloadHarness("qwen4-tailnet", { PI_LOOP_GUARD_THINKING_BUDGET: "off" })
  assert.equal(await off.emit("before_provider_request", { payload: payload() }), undefined)
})

test("keeps a thinking budget the caller already set", async () => {
  const { emit } = createPayloadHarness("qwen4-tailnet")
  const explicit = { ...payload(), thinking_budget_tokens: 64 }
  assert.equal(await emit("before_provider_request", { payload: explicit }), undefined)
})

test("removes tools from the wrap-up request so the model has to write its answer", async () => {
  // A live Qwen run ignored the "answer without tools" message, kept calling blocked tools,
  // and ended with no reply at all. Withholding the tool list makes the answer the only option.
  const stopAndRequest = async (provider: string) => {
    const { emit } = createPayloadHarness(provider)
    await emit("before_agent_start", { messageType: "user", prompt: "find blunder gaps" })
    for (let index = 0; index < 3; index++) await emit("tool_call", bashCall)
    await emit("before_agent_start", { messageType: "custom" })
    const request = { ...payload(), tools: [{ type: "function" }], tool_choice: "auto" }
    return (await emit("before_provider_request", { payload: request })) as Record<string, unknown> | undefined
  }

  const strict = await stopAndRequest("qwen4-tailnet")
  assert.ok(strict)
  assert.equal("tools" in strict, false)
  assert.equal("tool_choice" in strict, false)
  assert.deepEqual(strict.messages, [])

  // Hosted APIs can reject tool-use history without tool definitions, so only strict local providers lose tools.
  assert.equal(await stopAndRequest("anthropic"), undefined)
})

test("keeps tools on normal requests", async () => {
  const { emit } = createPayloadHarness("qwen4-tailnet")
  await emit("before_agent_start", { messageType: "user", prompt: "find blunder gaps" })
  const request = { ...payload(), tools: [{ type: "function" }] }
  const result = (await emit("before_provider_request", { payload: request })) as Record<string, unknown>
  assert.deepEqual(result.tools, [{ type: "function" }])
})

test("reminds strict providers of the tool budget so they answer before it runs out", async () => {
  // In a live run, Qwen had its findings by call 18 but kept exploring until all 40 calls were spent.
  const nudges = async (provider: string) => {
    const { emit } = createPayloadHarness(provider)
    await emit("before_agent_start", { messageType: "user", prompt: "find blunder gaps" })
    const nudged: number[] = []
    for (let index = 1; index <= 36; index++) {
      const input = { path: `f${index}.ts` }
      await emit("tool_call", { toolName: "read", input })
      const original = [{ type: "text", text: "file body" }]
      const result = (await emit("tool_result", { toolName: "read", input, content: original })) as
        | { content: Array<{ type: string; text: string }> }
        | undefined
      if (result) {
        assert.deepEqual(result.content[0], original[0])
        assert.match(result.content[1].text, new RegExp(`${index} of 40 tool calls`))
        assert.match(result.content[1].text, /answer now/)
        nudged.push(index)
      }
    }
    return nudged
  }
  assert.deepEqual(await nudges("qwen4-tailnet"), [15, 25, 35])
  assert.deepEqual(await nudges("anthropic"), [])
})

const RUMINATION = "Let me analyze derive_piece_blunder_features carefully. ".repeat(75)

function assistantTurn(thinking: string) {
  return { message: { role: "assistant", content: [{ type: "thinking", thinking }, { type: "toolCall", name: "bash" }] } }
}

test("forces an answer when a strict model repeats the same reasoning on consecutive turns", async () => {
  // A live Qwen session produced byte-identical 4,210-character thinking on 16 turns in a row.
  // Each turn the thinking cap cut the analysis off before a conclusion, the model made one more
  // different search, and its chat template dropped the old thinking, so it started over.
  const { emit } = createPayloadHarness("qwen4-tailnet")
  await emit("before_agent_start", { messageType: "user", prompt: "find blunder gaps" })

  await emit("message_end", assistantTurn(RUMINATION))
  assert.equal(await emit("tool_call", { toolName: "bash", input: { command: "rg a" } }), undefined)

  await emit("message_end", assistantTurn(RUMINATION))
  const blocked = (await emit("tool_call", { toolName: "bash", input: { command: "rg b" } })) as {
    block: boolean
    terminate?: boolean
    reason: string
  }
  assert.deepEqual([blocked.block, blocked.terminate], [true, true])
  assert.match(blocked.reason, /same reasoning/)

  await emit("agent_settled", {})
  await emit("before_agent_start", { messageType: "custom" })
  const request = { ...payload(), tools: [{ type: "function" }] }
  const result = (await emit("before_provider_request", { payload: request })) as Record<string, unknown>
  assert.equal("tools" in result, false)
})

test("does not treat short or changing reasoning as a loop", async () => {
  const { emit } = createPayloadHarness("qwen4-tailnet")
  await emit("before_agent_start", { messageType: "user", prompt: "find blunder gaps" })
  for (let index = 0; index < 5; index++) {
    await emit("message_end", assistantTurn("Read the file next."))
    assert.equal(await emit("tool_call", { toolName: "read", input: { path: `a${index}` } }), undefined)
  }
  for (let index = 0; index < 5; index++) {
    await emit("message_end", assistantTurn(`${index} `.repeat(400) + RUMINATION))
    assert.equal(await emit("tool_call", { toolName: "read", input: { path: `b${index}` } }), undefined)
  }
})

test("leaves other providers' reasoning alone", async () => {
  const { emit } = createPayloadHarness("anthropic")
  await emit("before_agent_start", { messageType: "user", prompt: "big task" })
  for (let index = 0; index < 3; index++) {
    await emit("message_end", assistantTurn(RUMINATION))
    assert.equal(await emit("tool_call", { toolName: "read", input: { path: `c${index}` } }), undefined)
  }
})
