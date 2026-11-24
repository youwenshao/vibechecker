import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { decryptTurn, encryptTurn } from "./envelope.ts";

const identity = {
  owner: "f634c029-7825-4cb9-8560-47609f001017",
  conversation: "f6e65788-694e-473c-b9eb-083a9eea0985",
  turn: "c6b1c5b2-08dd-45a6-b68c-5cf911a51b52",
};
const entry = { user: "請幫我查詢 CSCI2100", results: [] };

beforeEach(() => vi.stubEnv("AUTOCUSIS_HISTORY_KEK", Buffer.alloc(32, 7).toString("base64")));
afterEach(() => vi.unstubAllEnvs());

test("encrypts bilingual history with independent data keys and recovers it using canonical record IDs", () => {
  const upper = { ...identity, conversation: identity.conversation.toUpperCase() };
  const first = encryptTurn(entry, upper);
  const second = encryptTurn(entry, identity);
  expect(decryptTurn(first, identity)).toEqual(entry);
  expect(JSON.stringify(first)).not.toContain("CSCI2100");
  expect(first.key).not.toEqual(second.key);
  expect(first.content).not.toEqual(second.content);
});

test.each(["owner", "conversation", "turn"] as const)("authenticates the %s", (field) => {
  const first = encryptTurn(entry, identity);
  expect(() =>
    decryptTurn(first, { ...identity, [field]: "f012aa12-2de2-471f-8632-9720538701d6" }),
  ).toThrow();
});

test("rejects tampered ciphertext and rotated keys without decoding plaintext", () => {
  const envelope = encryptTurn(entry, identity);
  const bytes = Buffer.from(envelope.content, "base64");
  bytes[bytes.length - 1] ^= 1;
  expect(() => decryptTurn({ ...envelope, content: bytes.toString("base64") }, identity)).toThrow();
  vi.stubEnv("AUTOCUSIS_HISTORY_KEK", Buffer.alloc(32, 8).toString("base64"));
  expect(() => decryptTurn(envelope, identity)).toThrow();
});
