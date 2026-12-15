/** Cmd+A (Ctrl+A off Apple) opens and closes PiP, like Alt+A, outside text fields. */
export const pocketApi = 1;

const TEXT_FIELD = "input, textarea, select, [contenteditable]:not([contenteditable='false'])";

export default function setupPipCmdA() {
    const apple = /Mac|iPhone|iPad/.test(navigator.platform || navigator.userAgent);

    const onKey = (event) => {
        const mod = apple ? event.metaKey && !event.ctrlKey : event.ctrlKey && !event.metaKey;

        if (!mod || event.altKey || event.shiftKey || event.isComposing || event.code !== "KeyA") {
            return;
        }

        // In a text field, Cmd+A stays Select All.
        const target = event.composedPath()[0];

        if (target instanceof Element && target.closest(TEXT_FIELD)) {
            return;
        }

        // Take the key from page select-all, then hand the app its own Alt+A from a non-typing target.
        event.preventDefault();
        event.stopImmediatePropagation();
        document.body.dispatchEvent(
            new KeyboardEvent("keydown", { key: "a", code: "KeyA", altKey: true, bubbles: true, cancelable: true }),
        );
    };

    addEventListener("keydown", onKey, true);

    return () => removeEventListener("keydown", onKey, true);
}
