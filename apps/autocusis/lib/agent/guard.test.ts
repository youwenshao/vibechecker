import { expect, test } from "vitest";
import { redact } from "./guard.ts";

test.each([
  "HKID AB 123 456(A)",
  "香港身份證 Ａ１２３ ４５６（７）",
  "student number 1155-123-456",
  "學號 1155 123 456",
  "Phone +852 91234567",
  "Phone (852) 9123-4567",
])("redacts formatted identifiers in %s", (text) => {
  const redacted = redact(`${text}; take CSCI 2100 in term 2610.`);
  expect(redacted).toMatch(/\[redacted\]; take CSCI 2100 in term 2610\.$/);
  expect(redacted.split("[redacted]")[0]).not.toMatch(/\d/);
});
