/** Cmd+A (Ctrl+A off Apple) opens and closes PiP, like Alt+A, outside text fields (where it stays Select All). */
import type { Host, Web } from "./_pocket.d.ts";

export default function pipCmdA(_host: Host, web: Web) {
    web.client("pip-cmd-a.js");
}
