import { createHash, createHmac, randomUUID } from "node:crypto";
import {
  deviceIdentity as signedDeviceIdentity,
  equal,
  keyedDigest,
  secret,
} from "@vibechecker/server-kit";

export { env, readBody, verifyTurnstile } from "@vibechecker/server-kit";

export function digest(...parts: string[]) {
  return keyedDigest("CHECKS_SECRET", ...parts);
}

export function signedHeaders(
  method: string,
  path: string,
  body: string,
  timestamp = String(Math.floor(Date.now() / 1000)),
  id: string = randomUUID(),
) {
  const hash = createHash("sha256").update(body).digest("hex");
  const signature = createHmac("sha256", secret("INFERENCE_HMAC_SECRET"))
    .update([method, path, timestamp, id, hash].join("\n"))
    .digest("hex");
  return { "x-vibe-time": timestamp, "x-vibe-id": id, "x-vibe-signature": signature };
}

export function verifyHeartbeat(req: Request, body: string): number | null {
  const time = req.headers.get("x-vibe-time") ?? "";
  const nonce = req.headers.get("x-vibe-id") ?? "";
  if (
    !/^\d{10}$/.test(time) ||
    !/^[\da-f-]{36}$/.test(nonce) ||
    Math.abs(Date.now() / 1000 - Number(time)) > 60
  )
    return null;
  const expected = signedHeaders("POST", "/api/engine/heartbeat", body, time, nonce);
  return equal(req.headers.get("x-vibe-signature") ?? "", expected["x-vibe-signature"])
    ? Number(time)
    : null;
}

export function deviceIdentity(cookie?: string) {
  return signedDeviceIdentity("CHECKS_SECRET", cookie);
}

export function makeRetry(device: string, key: string) {
  const expiration = String(Math.floor(Date.now() / 1000) + 120);
  const id = randomUUID();
  return [expiration, id, digest("retry", device, key, expiration, id)].join(".");
}

export function verifyRetry(token: string, device: string, key: string): string | null {
  const [exp, id, mac, ...extra] = token.split(".");
  if (
    !exp ||
    !id ||
    !mac ||
    extra.length ||
    !/^\d{10}$/.test(exp) ||
    Number(exp) < Date.now() / 1000
  )
    return null;
  return equal(mac, digest("retry", device, key, exp, id)) ? digest("spent", id) : null;
}
