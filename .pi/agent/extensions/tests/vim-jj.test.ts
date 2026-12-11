import assert from "node:assert/strict";
import test from "node:test";

import { waitForValue } from "../lib/wait-for-value.ts";

const wait = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

test("finds the pi-vim editor when pi-vim installs it after an async session_start handler", async () => {
  let editorFactory: (() => string) | undefined;
  const found: Array<(() => string) | undefined> = [];

  waitForValue(() => editorFactory, { intervalMs: 5, timeoutMs: 1000 }, (value) => found.push(value));

  // Pi awaits each session_start handler in turn, so pi-vim can run long after a zero-delay timer.
  await wait(50);
  editorFactory = () => "pi-vim editor";
  await wait(50);

  assert.equal(found.length, 1);
  assert.equal(found[0]?.(), "pi-vim editor");
});

test("reports a missing editor once the timeout passes", async () => {
  const found: unknown[] = [];

  waitForValue(() => undefined, { intervalMs: 5, timeoutMs: 30 }, (value) => found.push(value));
  await wait(80);

  assert.deepEqual(found, [undefined]);
});

test("stops waiting when cancelled", async () => {
  const found: unknown[] = [];

  const cancel = waitForValue(() => undefined, { intervalMs: 5, timeoutMs: 30 }, (value) => found.push(value));
  cancel();
  await wait(80);

  assert.deepEqual(found, []);
});
