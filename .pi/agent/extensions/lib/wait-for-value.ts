export type WaitOptions = {
  intervalMs: number;
  timeoutMs: number;
};

/**
 * Poll `read` until it returns a value, then call `onDone` once with it.
 * Call `onDone` with `undefined` when the timeout passes. The returned function cancels the wait.
 */
export function waitForValue<T>(
  read: () => T | undefined,
  { intervalMs, timeoutMs }: WaitOptions,
  onDone: (value: T | undefined) => void,
): () => void {
  const deadline = Date.now() + timeoutMs;
  let timer: ReturnType<typeof setTimeout> | undefined;

  const check = () => {
    timer = undefined;
    const value = read();
    if (value !== undefined || Date.now() >= deadline) {
      onDone(value);
      return;
    }
    timer = setTimeout(check, intervalMs);
  };

  timer = setTimeout(check, 0);
  return () => {
    if (timer) clearTimeout(timer);
    timer = undefined;
  };
}
