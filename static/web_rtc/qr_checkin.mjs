export class QrScannerUnavailableError extends Error {
  constructor(message = "QR scanning is not supported by this browser") {
    super(message);
    this.name = "QrScannerUnavailableError";
  }
}

export function extractActionPayload(value) {
  if (!value || typeof value !== "object" || Array.isArray(value)) return null;
  if (typeof value.action_type === "string" && value.action_type.trim()) return value;

  if (value.object !== "message.user") return null;
  let content = value.content;
  if (typeof content === "string") {
    try {
      content = JSON.parse(content);
    } catch (_) {
      return null;
    }
  }
  if (!content || typeof content !== "object" || Array.isArray(content)) return null;
  return typeof content.action_type === "string" && content.action_type.trim() ? content : null;
}

function defaultSleep(milliseconds) {
  return new Promise((resolve) => setTimeout(resolve, milliseconds));
}

export async function scanQrFrames({
  detector,
  frameSource,
  timeoutMs = 10_000,
  intervalMs = 150,
  now = () => Date.now(),
  sleep = defaultSleep,
}) {
  if (!detector || typeof detector.detect !== "function") {
    throw new QrScannerUnavailableError();
  }
  const deadline = now() + timeoutMs;
  while (true) {
    const codes = await detector.detect(frameSource);
    const rawValue = codes.find((code) => typeof code?.rawValue === "string" && code.rawValue.trim())?.rawValue;
    if (rawValue) return rawValue.trim();
    if (now() >= deadline) return null;
    await sleep(Math.min(intervalMs, Math.max(deadline - now(), 0)));
  }
}
