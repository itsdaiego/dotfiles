import type {
  ExtensionAPI,
  ExtensionContext,
  ModelRoute,
  ModelRouteRequest,
} from "@earendil-works/pi-coding-agent";

import {
  MODEL_CANDIDATES,
  buildRoutingContext,
  chooseCandidate,
  directCandidate,
} from "../../../pi-durable/extensions/_jev-auto-policy.ts";

export { MODEL_CANDIDATES, buildRoutingContext };

const STATUS_ID = "jev-route";

type JevState = { provider: string; id: string };
type JevRequest = ModelRouteRequest<JevState>;

function routeTo(
  request: JevRequest,
  model: ModelRoute["model"],
  thinkingLevel = request.thinkingLevel,
  state?: JevState,
): ModelRoute<JevState> {
  return { model, thinkingLevel, state };
}

function displayChoice(ctx: ExtensionContext, label: string): void {
  ctx.ui?.setStatus(STATUS_ID, `Jev → ${label}`);
}

function candidateFor(provider: string, id: string) {
  return MODEL_CANDIDATES.find((candidate) => candidate.provider === provider && candidate.id === id);
}

function labelFor(provider: string, id: string): string {
  return candidateFor(provider, id)?.label ?? id;
}

export default function registerJevAuto(pi: ExtensionAPI) {
  pi.registerVirtualModel<JevState>({
    provider: "jev",
    id: "auto",
    name: "Auto (Jev)",
    thinkingLevels: ["low", "medium", "high", "xhigh"],
    contextWindow: 272_000,
    maxTokens: 128_000,
    input: ["text", "image"],
    async route(request, ctx) {
      const sticky = request.reason === "retry" ? request.failed : request.previous;
      if (request.reason !== "user" && sticky && candidateFor(sticky.model.provider, sticky.model.id)) {
        displayChoice(ctx, labelFor(sticky.model.provider, sticky.model.id));
        return routeTo(request, sticky.model, sticky.thinkingLevel ?? request.thinkingLevel);
      }

      if (request.reason === "user" && request.state) {
        const { provider, id } = request.state;
        const available = await ctx.modelRegistry.getAvailable();
        const model = candidateFor(provider, id) && available.find((entry) => entry.provider === provider && entry.id === id);
        if (model) {
          displayChoice(ctx, labelFor(provider, id));
          return routeTo(request, model);
        }
      }

      const selected = request.reason === "direct"
        ? await directCandidate(ctx.modelRegistry)
        : await chooseCandidate(ctx.modelRegistry, request.messages, request.signal);
      displayChoice(ctx, selected.candidate.label);
      return routeTo(
        request,
        selected.model,
        request.thinkingLevel,
        request.reason === "direct" ? undefined : { provider: selected.model.provider, id: selected.model.id },
      );
    },
  });

  pi.on("model_select", (event, ctx) => {
    if (event.model.provider !== "jev" || event.model.id !== "auto") {
      ctx.ui.setStatus(STATUS_ID, undefined);
    }
  });

  pi.on("session_shutdown", (_event, ctx) => {
    ctx.ui.setStatus(STATUS_ID, undefined);
  });
}
