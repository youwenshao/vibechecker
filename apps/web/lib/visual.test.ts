import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import en from "../messages/en.json";
import zh from "../messages/zh-HK.json";
import { wordCount } from "./essay";

const css = readFileSync(new URL("../app/globals.css", import.meta.url), "utf8");
function luminance(hex: string) {
  const components = hex.slice(1).match(/../g)!.map((pair) => parseInt(pair, 16) / 255)
    .map((s) => s <= .04045 ? s / 12.92 : ((s + .055) / 1.055) ** 2.4);
  return components[0] * .2126 + components[1] * .7152 + components[2] * .0722;
}
function contrast(a: string, b: string) {
  const [lo, hi] = [luminance(a), luminance(b)].sort((x, y) => x - y);
  return (hi + .05) / (lo + .05);
}
function keys(value: Record<string, unknown>, prefix = ""): string[] {
  return Object.entries(value).flatMap(([key, v]) => typeof v === "object" && v
    ? keys(v as Record<string, unknown>, prefix + key + ".") : [prefix + key]).sort();
}
describe("UI checks", () => {
  it("has complete English and Hong Kong Chinese catalogues", () => expect(keys(en)).toEqual(keys(zh)));
  it("names VibeChecker and states the OAuth limits in English", () => {
    expect(en.chrome.brand).toBe("vibechecker");
    expect(en.home.pageTitle.startsWith("VibeChecker")).toBe(true);
    expect(en.home.subline.startsWith("VibeChecker")).toBe(true);
    expect(en.home.subline).toContain("estimates whether an English essay resembles AI-written text");
    expect(en.home.subline).toContain("without an account");
    expect(en.home.googleNotice).toContain("does not use Google APIs or Google user data");
    expect(en.home.googleNotice).toContain("non-consensual intimate imagery");
    expect(en.home.privacyUrl).toBe("https://vibechecker.io/en/privacy");
    expect(en.policy.operator).toContain("VibeChecker");
    expect(en.policy.google).toContain("Google account email address");
    expect(en.policy.googleLimits).toContain("non-consensual intimate imagery");
    expect(en.policy.rightsTitle).toContain("PDPO");
    expect(zh.chrome.brand).toBe("vibechecker");
    expect(zh.home.subline.startsWith("VibeChecker")).toBe(true);
    expect(zh.home.privacyUrl).toBe("https://vibechecker.io/zh-HK/privacy");
    expect(zh.policy.transfersTitle).toBe("服務供應商及跨境傳送");
  });
  it("counts Unicode words, internal apostrophes and hyphens", () => {
    expect(wordCount("cafe\u0301 — 2026, student’s, shelf-life. 😀")).toBe(4);
    expect(wordCount("　")).toBe(0);
  });
  it("meets AA contrast for foreground/background pairs used by the Editorial Engineering theme", () => {
    const token = (name: string) => css.match(new RegExp("--color-" + name + ": (#[a-f0-9]{6})"))![1];
    const pairs: [string, string[]][] = [
      ["ink", ["paper", "paper-2", "lime", "lime-100", "lime-200"]],
      ["muted", ["paper", "paper-2"]],
      ["lime-ink", ["paper", "paper-2"]],
      ["sem-low", ["paper", "paper-2"]],
      ["sem-mixed", ["paper", "paper-2"]],
      ["sem-high", ["paper", "paper-2"]],
      ["lime", ["night", "obsidian-2", "ink"]],
      ["paper", ["ink", "night", "obsidian-2", "sem-low", "sem-mixed", "sem-high"]],
    ];
    for (const [text, backgrounds] of pairs) {
      for (const background of backgrounds) {
        expect(contrast(token(text), token(background)), text + " on " + background).toBeGreaterThanOrEqual(4.5);
      }
    }
  });
});
