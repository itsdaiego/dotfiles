import type { ExtensionAPI } from "@earendil-works/pi-coding-agent"

// Some models (notably small, heavily quantized local ones) can repeat the same tool call
// for hundreds of turns. Compaction then hides the earlier attempts from the model, so it
// keeps "rediscovering" the call. This guard keeps its own per-prompt history outside the
// model context, blocks exact repeats, and ends the run when the model will not stop.
//
// The same models also stall without repeating anything: they find the answer, then spend
// tens of thousands of reasoning tokens second-guessing it inside one turn. Strict providers
// therefore get a per-turn thinking budget, which llama.cpp enforces by closing the reasoning
// block and making the model write its reply.

export type LoopGuardPolicy = {
  maxIdenticalCalls: number
  maxBlockedCalls: number
  toolCallBudget: number | null
}

export type LoopGuardDecision = {
  action: "allow" | "block" | "stop"
  reason?: string
}

type JsonLike = string | number | boolean | null | undefined | JsonLike[] | { [key: string]: JsonLike }

const DEFAULT_POLICY: LoopGuardPolicy = { maxIdenticalCalls: 2, maxBlockedCalls: 3, toolCallBudget: null }
const STRICT_POLICY: LoopGuardPolicy = { maxIdenticalCalls: 1, maxBlockedCalls: 2, toolCallBudget: 40 }
const DEFAULT_STRICT_PROVIDERS = ["qwen4-tailnet"]
const DEFAULT_THINKING_BUDGET = 1024
const WRAP_UP_THINKING_BUDGET = 256
const THINKING_BUDGET_FIELD = "thinking_budget_tokens"
// Small models tend to keep exploring after they already have the answer. A short reminder in
// the tool result, which the model reads, gets them to answer before the hard budget stops them.
const FIRST_BUDGET_REMINDER = 15
// A capped model can also loop inside its reasoning: the cap cuts the same analysis off before
// a conclusion, the model makes one more (different) tool call, and the chat template drops the
// old reasoning, so the next turn starts the same analysis again. Repeated reasoning longer
// than this is treated like a repeated tool call.
const MIN_REPEATED_THINKING_CHARS = 1000
const REPEATED_THINKING_OVERLAP = 0.9
const REPEATED_THINKING_REASON =
  "you produced the same reasoning on consecutive turns without reaching a conclusion, so tool use is stopped. " +
  "Answer the user now with what you have already found."
const BUDGET_REMINDER_INTERVAL = 10
const STATE_CHANGING_TOOLS = new Set(["edit", "write"])
// Polling tools legitimately repeat the same arguments while they wait for background work.
const POLLING_TOOLS = new Set(["bg_wait", "subagent", "subagent_supervisor", "contact_supervisor"])
const WRAP_UP_MESSAGE =
  "Loop guard: you were repeating tool calls without making progress, so tool use is stopped for this request. " +
  "Answer the user's last request now, without calling tools, using only what you have already found. " +
  "Say plainly what you could not verify."

function normalize(value: JsonLike): JsonLike {
  if (typeof value === "string") return value.trim()
  if (Array.isArray(value)) return value.map(normalize)
  if (value && typeof value === "object") {
    return Object.fromEntries(
      Object.keys(value)
        .sort()
        .map((key) => [key, normalize(value[key])]),
    )
  }
  return value
}

export function callFingerprint(toolName: string, input: object): string {
  return `${toolName}:${JSON.stringify(normalize(input as JsonLike))}`
}

export class LoopGuard {
  private counts = new Map<string, number>()
  private toolCalls = 0
  private blockedCalls = 0

  get toolCallCount(): number {
    return this.toolCalls
  }

  reset(): void {
    this.counts.clear()
    this.toolCalls = 0
    this.blockedCalls = 0
  }

  decide(toolName: string, input: object, policy: LoopGuardPolicy): LoopGuardDecision {
    if (POLLING_TOOLS.has(toolName)) return { action: "allow" }

    if (policy.toolCallBudget !== null && this.toolCalls >= policy.toolCallBudget) {
      return this.refuse(
        `Tool-call budget of ${policy.toolCallBudget} for this request is used up. ` +
          "Stop exploring and answer the user with what you have.",
        policy,
      )
    }

    const fingerprint = callFingerprint(toolName, input)
    const previous = this.counts.get(fingerprint) ?? 0

    if (previous >= policy.maxIdenticalCalls) {
      return this.refuse(
        `You already ran this exact ${toolName} call ${previous} time(s) for this request and its result has not changed. ` +
          "Do not run it again. Use the earlier result, try something different, or answer the user now.",
        policy,
      )
    }

    this.toolCalls++
    if (STATE_CHANGING_TOOLS.has(toolName)) {
      this.counts.clear()
    } else {
      this.counts.set(fingerprint, previous + 1)
    }
    return { action: "allow" }
  }

  private refuse(reason: string, policy: LoopGuardPolicy): LoopGuardDecision {
    this.blockedCalls++
    return { action: this.blockedCalls >= policy.maxBlockedCalls ? "stop" : "block", reason }
  }
}

type LoopGuardOptions = { env?: Record<string, string | undefined> }
function strictProviders(env: Record<string, string | undefined>): Set<string> {
  const configured = env.PI_LOOP_GUARD_STRICT_PROVIDERS
  const providers = configured === undefined ? DEFAULT_STRICT_PROVIDERS : configured.split(",")
  return new Set(providers.map((provider) => provider.trim()).filter(Boolean))
}

// Returns null when the operator turned the cap off with "off" or "0".
function thinkingBudget(env: Record<string, string | undefined>): number | null {
  const configured = env.PI_LOOP_GUARD_THINKING_BUDGET?.trim()
  if (configured === undefined || configured === "") return DEFAULT_THINKING_BUDGET
  const parsed = Number(configured)
  if (!Number.isInteger(parsed) || parsed <= 0) return null
  return parsed
}

function thinkingText(message: unknown): string {
  const content = (message as { content?: unknown })?.content
  if (!Array.isArray(content)) return ""
  return content
    .filter((part) => part?.type === "thinking" && typeof part.thinking === "string")
    .map((part) => part.thinking as string)
    .join("")
    .trim()
}

export function isRepeatedThinking(previous: string, current: string): boolean {
  const shorter = Math.min(previous.length, current.length)
  if (shorter < MIN_REPEATED_THINKING_CHARS) return false
  let shared = 0
  while (shared < shorter && previous[shared] === current[shared]) shared++
  return shared >= shorter * REPEATED_THINKING_OVERLAP
}

export default function registerLoopGuard(pi: ExtensionAPI, options: LoopGuardOptions = {}) {
  const env = options.env ?? process.env
  const strict = strictProviders(env)
  const budget = thinkingBudget(env)
  const guard = new LoopGuard()
  let stopped = false
  let stopReason = "tool use is stopped for this request. Answer without tools."
  let lastThinking = ""
  let wrapUpSent = false
  let lastReminderAt = 0

  pi.on("before_agent_start", (event) => {
    if (event.messageType !== "user") return
    guard.reset()
    stopped = false
    wrapUpSent = false
    lastReminderAt = 0
    lastThinking = ""
    stopReason = "tool use is stopped for this request. Answer without tools."
  })

  pi.on("message_end", (event, ctx) => {
    const message = (event as { message?: { role?: string } }).message
    const provider = ctx.model?.provider
    if (stopped || message?.role !== "assistant" || provider === undefined || !strict.has(provider)) return
    const thinking = thinkingText(message)
    if (thinking === "") return
    if (isRepeatedThinking(lastThinking, thinking)) {
      stopped = true
      stopReason = REPEATED_THINKING_REASON
      ctx.ui.notify(`Loop guard stopped repeated reasoning: ${REPEATED_THINKING_REASON}`, "warning")
    }
    lastThinking = thinking
  })

  pi.on("tool_call", (event, ctx) => {
    if (stopped) {
      return { block: true, reason: `Loop guard: ${stopReason}`, terminate: true }
    }

    const provider = ctx.model?.provider
    const policy = provider !== undefined && strict.has(provider) ? STRICT_POLICY : DEFAULT_POLICY
    const decision = guard.decide(event.toolName, event.input, policy)

    if (decision.action === "allow") return
    if (decision.action === "block") return { block: true, reason: `Loop guard: ${decision.reason}` }

    stopped = true
    ctx.ui.notify(`Loop guard stopped repeated tool calls: ${decision.reason}`, "warning")
    return { block: true, reason: `Loop guard: ${decision.reason}`, terminate: true }
  })

  pi.on("tool_result", (event, ctx) => {
    const provider = ctx.model?.provider
    if (provider === undefined || !strict.has(provider) || STRICT_POLICY.toolCallBudget === null) return
    const used = guard.toolCallCount
    const due =
      used >= FIRST_BUDGET_REMINDER && (used - FIRST_BUDGET_REMINDER) % BUDGET_REMINDER_INTERVAL === 0
    if (!due || used === lastReminderAt) return
    lastReminderAt = used
    const reminder =
      `Loop guard: you have made ${used} of ${STRICT_POLICY.toolCallBudget} tool calls for this request. ` +
      "If you already have enough evidence, stop calling tools and answer now. " +
      "Only keep going if a specific fact you still need would change the answer."
    return { content: [...event.content, { type: "text", text: reminder }] }
  })

  pi.on("before_provider_request", (event, ctx) => {
    const provider = ctx.model?.provider
    if (provider === undefined || !strict.has(provider)) return
    const payload = event.payload as Record<string, unknown> | null
    if (!payload || typeof payload !== "object") return

    let next: Record<string, unknown> | undefined
    if (stopped) {
      // A model that ignores the wrap-up message keeps calling blocked tools and ends with no
      // reply. Without a tool list, writing the answer is the only thing it can do.
      const { tools: _tools, tool_choice: _toolChoice, ...rest } = payload
      next = rest
    }
    if (budget !== null && !(THINKING_BUDGET_FIELD in payload)) {
      const cap = stopped ? Math.min(budget, WRAP_UP_THINKING_BUDGET) : budget
      next = { ...(next ?? payload), [THINKING_BUDGET_FIELD]: cap }
    }
    return next
  })

  pi.on("agent_settled", () => {
    if (!stopped || wrapUpSent) return
    wrapUpSent = true
    pi.sendMessage({ customType: "loop-guard", content: WRAP_UP_MESSAGE, display: true }, { triggerTurn: true })
  })
}
