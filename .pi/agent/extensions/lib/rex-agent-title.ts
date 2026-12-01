function normalizeSessionName(value: string): string {
  return value
    .normalize("NFKD")
    .replace(/[^\x00-\x7F]/g, "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "");
}

export function buildRexAgentTitle(sessionName: string, _workspace: string, maxLength = 72): string {
  const prefix = "π - ";
  const content = normalizeSessionName(sessionName) || "pi";
  const fullTitle = `${prefix}${content}`;

  if ([...fullTitle].length <= maxLength) {
    return fullTitle;
  }

  const available = Math.max(1, maxLength - [...prefix].length - 1);
  const characters = [...content];
  const rawShortened = characters.slice(0, available).join("");
  let shortened = rawShortened.trimEnd();
  const cutsInsideWord =
    characters.length > available &&
    /\S/.test(characters[available - 1] ?? "") &&
    /\S/.test(characters[available] ?? "");
  if (cutsInsideWord) {
    shortened = shortened.replace(/(?:-[^-]*|\s+\S*)$/, "") || shortened;
  }

  return `${prefix}${shortened}…`;
}
