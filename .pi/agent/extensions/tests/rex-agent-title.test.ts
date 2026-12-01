import assert from "node:assert/strict";
import test from "node:test";

import { buildRexAgentTitle } from "../lib/rex-agent-title.ts";

test("uses the semantic Pi session name instead of the raw request", () => {
  assert.equal(
    buildRexAgentTitle(
      "fix-pi-session-names",
      "https://butlerlabs.slack.com/archives/example",
    ),
    "π - fix-pi-session-names",
  );
});

test("never puts a raw link in the Rex title while naming is pending", () => {
  assert.equal(
    buildRexAgentTitle("", "https://butlerlabs.slack.com/archives/example"),
    "π - pi",
  );
});

test("keeps titles short enough for the Rex picker", () => {
  assert.equal(
    buildRexAgentTitle("make-rex-show-semantic-session-names", "eve", 20),
    "π - make-rex-show…",
  );
});
