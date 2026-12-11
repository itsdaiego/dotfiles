/**
 * Syncs pi's light/dark theme with the active Omarchy theme.
 *
 * Omarchy light themes include:
 *   ~/.config/omarchy/current/theme/light.mode
 *
 * On a machine without Omarchy, the extension does nothing and the theme from
 * settings.json stays active.
 */

import { existsSync } from "node:fs";
import { join } from "node:path";
import type { ExtensionAPI, ExtensionContext } from "@earendil-works/pi-coding-agent";

const home = process.env.HOME ?? "";
const defaultThemeDir = join(home, ".config/omarchy/current/theme");

function omarchyPiTheme(themeDir: string): "light" | "dark" | undefined {
	if (!existsSync(themeDir)) return undefined;
	return existsSync(join(themeDir, "light.mode")) ? "light" : "dark";
}

// Pass a Theme object: ctx.ui.setTheme(name) also saves the name to settings.json.
function applyTheme(ctx: ExtensionContext, name: "light" | "dark") {
	const theme = ctx.ui.getTheme(name);
	if (theme) ctx.ui.setTheme(theme);
}

export function registerOmarchySystemTheme(pi: ExtensionAPI, themeDir: string) {
	let intervalId: ReturnType<typeof setInterval> | null = null;

	pi.on("session_start", (_event, ctx) => {
		let currentTheme = omarchyPiTheme(themeDir);
		if (!currentTheme) return;
		applyTheme(ctx, currentTheme);

		intervalId = setInterval(() => {
			const nextTheme = omarchyPiTheme(themeDir);
			if (nextTheme && nextTheme !== currentTheme) {
				currentTheme = nextTheme;
				applyTheme(ctx, currentTheme);
			}
		}, 2000);
	});

	pi.on("session_shutdown", () => {
		if (intervalId) {
			clearInterval(intervalId);
			intervalId = null;
		}
	});
}

export default function (pi: ExtensionAPI) {
	registerOmarchySystemTheme(pi, defaultThemeDir);
}
