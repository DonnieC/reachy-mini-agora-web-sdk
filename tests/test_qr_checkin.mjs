import assert from "node:assert/strict";
import test from "node:test";

import {
  QrScannerUnavailableError,
  extractActionPayload,
  scanQrFrames,
} from "../static/web_rtc/qr_checkin.mjs";

test("extracts a nested ConvoAI check-in action", () => {
  assert.deepEqual(
    extractActionPayload({
      object: "message.user",
      content: '{"action_type":"check_in_luma"}',
    }),
    { action_type: "check_in_luma" },
  );
});

test("returns a direct action and rejects malformed content", () => {
  assert.deepEqual(extractActionPayload({ action_type: "dance" }), { action_type: "dance" });
  assert.equal(extractActionPayload({ object: "message.user", content: "not-json" }), null);
  assert.equal(extractActionPayload(null), null);
});

test("scans until the first QR and stops", async () => {
  let calls = 0;
  const detector = {
    detect: async () => {
      calls += 1;
      return calls === 3 ? [{ rawValue: "https://luma.com/check-in/e?pk=g-x" }] : [];
    },
  };

  const result = await scanQrFrames({
    detector,
    frameSource: {},
    timeoutMs: 1000,
    intervalMs: 0,
    sleep: async () => {},
  });

  assert.equal(result, "https://luma.com/check-in/e?pk=g-x");
  assert.equal(calls, 3);
});

test("returns null when the scanning window expires", async () => {
  let clock = 0;
  const result = await scanQrFrames({
    detector: { detect: async () => [] },
    frameSource: {},
    timeoutMs: 300,
    intervalMs: 150,
    now: () => clock,
    sleep: async (milliseconds) => {
      clock += milliseconds;
    },
  });

  assert.equal(result, null);
  assert.equal(clock, 300);
});

test("throws a typed error when QR detection is unavailable", async () => {
  await assert.rejects(
    scanQrFrames({ detector: null, frameSource: {} }),
    QrScannerUnavailableError,
  );
});
