import { createHmac, randomUUID, timingSafeEqual } from "node:crypto";

export function env(name: string): string {
  const value = process.env[name];
  if (!value) throw Error(`Missing ${name}`);
  return value;
}

export function secret(name: string) {
  const key = env(name);
  if (Buffer.byteLength(key) < 32) throw Error(`Short ${name}`);
  return key;
}

export function equal(a: string, b: string): boolean {
  const x = Buffer.from(a);
  const y = Buffer.from(b);
  return x.length === y.length && timingSafeEqual(x, y);
}

export function keyedDigest(secretName: string, ...parts: string[]) {
  return createHmac("sha256", secret(secretName)).update(JSON.stringify(parts)).digest("hex");
}

export function deviceIdentity(secretName: string, cookie?: string) {
  const [id, mac] = (cookie ?? "").split(".");
  const valid =
    id !== undefined &&
    /^[\da-f-]{36}$/.test(id) &&
    equal(mac ?? "", keyedDigest(secretName, "device", id));
  const uuid = valid ? id : randomUUID();
  return { id: uuid, cookie: `${uuid}.${keyedDigest(secretName, "device", uuid)}` };
}

export async function readBody(req: Request, max: number) {
  if (Number(req.headers.get("content-length")) > max) throw new RangeError();
  const reader = req.body?.getReader();
  if (!reader) return "";
  const chunks: Uint8Array[] = [];
  let size = 0;
  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      size += value.length;
      if (size > max) {
        await reader.cancel();
        throw new RangeError();
      }
      chunks.push(value);
    }
  } finally {
    reader.releaseLock();
  }
  return new TextDecoder("utf-8", { fatal: true }).decode(Buffer.concat(chunks));
}

export async function verifyTurnstile(token: string, ip: string, action: string) {
  const override = process.env.TURNSTILE_VERIFY_URL;
  if (
    override &&
    (process.env.VERCEL ||
      !["localhost", "127.0.0.1", "[::1]"].includes(new URL(override).hostname))
  )
    throw Error("Invalid verification endpoint");
  const hosts = env("TURNSTILE_HOSTNAMES")
    .split(",")
    .map((host) => host.trim());
  const params = new URLSearchParams({ secret: env("TURNSTILE_SECRET"), response: token });
  if (ip !== "unknown") params.set("remoteip", ip);
  const response = await fetch(
    override || "https://challenges.cloudflare.com/turnstile/v0/siteverify",
    {
      method: "POST",
      body: params,
      cache: "no-store",
      redirect: "error",
      signal: AbortSignal.timeout(8000),
    },
  );
  if (!response.ok) throw Error("Verification unavailable");
  const result = await response.json();
  return result.success === true && result.action === action && hosts.includes(result.hostname);
}
