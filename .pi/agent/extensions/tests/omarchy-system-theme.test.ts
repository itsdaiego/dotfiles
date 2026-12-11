import assert from "node:assert/strict";
import { mkdtemp, mkdir } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import test from "node:test";

import { registerOmarchySystemTheme } from "../omarchy-system-theme.ts";

type Handler = (event: unknown, ctx: unknown) => void;

function startSession(themeDir: string) {
  const handlers = new Map<string, Handler>();
  const pi = { on: (name: string, handler: Handler) => handlers.set(name, handler) };
  const applied: unknown[] = [];
  const themes = { dark: { name: "dark" }, light: { name: "light" } };
  const ctx = {
    ui: {
      getTheme: (name: "dark" | "light") => themes[name],
      setTheme: (theme: unknown) => applied.push(theme),
    },
  };

  registerOmarchySystemTheme(pi as never, themeDir);
  handlers.get("session_start")?.({}, ctx);
  handlers.get("session_shutdown")?.({}, ctx);
  return { applied, themes };
}

test("keeps the configured theme when Omarchy is not installed", async () => {
  const home = await mkdtemp(join(tmpdir(), "omarchy-theme-"));

  const { applied } = startSession(join(home, ".config/omarchy/current/theme"));

  assert.deepEqual(applied, []);
});

test("applies the Omarchy appearance without saving a theme name", async () => {
  const themeDir = join(await mkdtemp(join(tmpdir(), "omarchy-theme-")), "theme");
  await mkdir(themeDir, { recursive: true });

  const { applied, themes } = startSession(themeDir);

  assert.deepEqual(applied, [themes.dark]);
});
