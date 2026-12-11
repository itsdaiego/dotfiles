import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";
import { matchesKey } from "@earendil-works/pi-tui";
import { waitForValue } from "./lib/wait-for-value.ts";

type VimMode = "insert" | "normal" | "visual" | "visual-line";

type VimEditor = {
  getMode(): VimMode;
  handleInput(data: string): void;
};

const JJ_TIMEOUT_MS = 300;
const EDITOR_POLL_MS = 25;
const EDITOR_WAIT_MS = 10_000;

function isVimEditor(editor: unknown): editor is VimEditor {
  return (
    typeof editor === "object" &&
    editor !== null &&
    "getMode" in editor &&
    typeof editor.getMode === "function" &&
    "handleInput" in editor &&
    typeof editor.handleInput === "function"
  );
}

export default function (pi: ExtensionAPI) {
  let cancelInstall: (() => void) | undefined;
  let stop: (() => void) | undefined;

  pi.on("session_start", (_event, ctx) => {
    if (ctx.mode !== "tui") return;

    // pi-vim registers its editor in its own session_start handler. Pi awaits each handler in
    // turn, so an async handler between the two can delay pi-vim past any fixed timer.
    cancelInstall?.();
    cancelInstall = waitForValue(() => ctx.ui.getEditorComponent(), {
      intervalMs: EDITOR_POLL_MS,
      timeoutMs: EDITOR_WAIT_MS,
    }, (previous) => {
      cancelInstall = undefined;
      if (!previous) {
        ctx.ui.notify("vim-jj requires pi-vim to load first.", "warning");
        return;
      }

      ctx.ui.setEditorComponent((tui, theme, keybindings) => {
        const editor = previous(tui, theme, keybindings);
        if (!isVimEditor(editor)) {
          ctx.ui.notify("vim-jj could not find the pi-vim editor.", "warning");
          return editor;
        }

        const originalHandleInput = editor.handleInput.bind(editor);
        let pendingJTimer: ReturnType<typeof setTimeout> | undefined;

        const flushPendingJ = () => {
          if (!pendingJTimer) return;
          clearTimeout(pendingJTimer);
          pendingJTimer = undefined;
          originalHandleInput("j");
        };

        editor.handleInput = (data: string) => {
          if (matchesKey(data, "ctrl+c")) {
            if (pendingJTimer) {
              clearTimeout(pendingJTimer);
              pendingJTimer = undefined;
            }
            const wasInNormalMode = editor.getMode() === "normal";
            originalHandleInput(data);
            // Pi clears the prompt but preserves modal state, which otherwise leaves it unable to accept text.
            if (wasInNormalMode && editor.getMode() === "normal") {
              originalHandleInput("i");
            }
            return;
          }

          if (pendingJTimer) {
            if (data === "j" && editor.getMode() === "insert") {
              clearTimeout(pendingJTimer);
              pendingJTimer = undefined;
              originalHandleInput("\x1b");
              return;
            }
            flushPendingJ();
          }

          if (data === "j" && editor.getMode() === "insert") {
            pendingJTimer = setTimeout(() => {
              pendingJTimer = undefined;
              originalHandleInput("j");
              tui.requestRender();
            }, JJ_TIMEOUT_MS);
            return;
          }

          originalHandleInput(data);
        };

        stop = () => {
          if (pendingJTimer) clearTimeout(pendingJTimer);
          pendingJTimer = undefined;
        };
        return editor;
      });
    });
  });

  pi.on("session_shutdown", () => {
    cancelInstall?.();
    cancelInstall = undefined;
    stop?.();
    stop = undefined;
  });
}
