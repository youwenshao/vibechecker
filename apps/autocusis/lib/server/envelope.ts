import { createCipheriv, createDecipheriv, randomBytes } from "node:crypto";
import { env } from "@vibechecker/server-kit";
import type { TurnContent } from "../planner-contract.ts";

type Identity = { owner: string; conversation: string; turn: string };
export type HistoryEnvelope = { version: 1; key: string; content: string };

function wrappingKey() {
  const key = Buffer.from(env("AUTOCUSIS_HISTORY_KEK"), "base64");
  if (key.length !== 32) throw new Error("Invalid AutoCUSIS history key");
  return key;
}
function associatedData(purpose: string, { owner, conversation, turn }: Identity) {
  return Buffer.from(
    JSON.stringify([
      "autocusis",
      1,
      purpose,
      owner.toLowerCase(),
      conversation.toLowerCase(),
      turn.toLowerCase(),
    ]),
  );
}
function seal(bytes: Buffer, key: Buffer, aad: Buffer) {
  const iv = randomBytes(12);
  const cipher = createCipheriv("aes-256-gcm", key, iv);
  cipher.setAAD(aad);
  const encrypted = Buffer.concat([cipher.update(bytes), cipher.final()]);
  return Buffer.concat([iv, cipher.getAuthTag(), encrypted]).toString("base64");
}
function open(encoded: string, key: Buffer, aad: Buffer) {
  const packed = Buffer.from(encoded, "base64");
  const decipher = createDecipheriv("aes-256-gcm", key, packed.subarray(0, 12));
  decipher.setAAD(aad);
  decipher.setAuthTag(packed.subarray(12, 28));
  return Buffer.concat([decipher.update(packed.subarray(28)), decipher.final()]);
}
export function encryptTurn(content: TurnContent, identity: Identity): HistoryEnvelope {
  const payload = Buffer.from(JSON.stringify(content));
  if (payload.length > 2_800_000) throw new Error("Planner history limit");
  const key = randomBytes(32);
  return {
    version: 1,
    key: seal(key, wrappingKey(), associatedData("key", identity)),
    content: seal(payload, key, associatedData("content", identity)),
  };
}
export function decryptTurn(envelope: HistoryEnvelope, identity: Identity): TurnContent {
  if (envelope.version !== 1) throw new Error("Invalid AutoCUSIS history version");
  const key = open(envelope.key, wrappingKey(), associatedData("key", identity));
  return JSON.parse(
    open(envelope.content, key, associatedData("content", identity)).toString("utf8"),
  );
}
