import { compact, type ExtensionAPI } from "@earendil-works/pi-coding-agent";

const CAVEMAN_COMPACTION = [
  "Apply lossless Caveman Compression to every prose field in this checkpoint.",
  "Preserve every fact, number, name, path, constraint, exception, decision, and logical step exactly.",
  "Use short atomic active-voice sentences. Remove only predictable grammar, articles, connectives, and filler.",
  "Keep the required headings, checklist markers, file paths, function names, error messages, and XML file lists unchanged.",
].join(" ");

export default function (pi: ExtensionAPI) {
  // Replace Pi's normal compaction with the same compactor plus Caveman's
  // lossless-compression instructions. This applies to manual and automatic compaction.
  pi.on("session_before_compact", async (event, ctx) => {
    const auth = await ctx.modelRegistry.getApiKeyAndHeaders(ctx.model);
    if (!auth.ok) return;

    const instructions = [CAVEMAN_COMPACTION, event.customInstructions]
      .filter(Boolean)
      .join("\n\n");
    const result = await compact(
      event.preparation,
      ctx.model,
      auth.apiKey,
      auth.headers,
      instructions,
      event.signal,
      ctx.thinkingLevel,
      undefined,
      auth.env,
    );

    return { compaction: result };
  });
}
