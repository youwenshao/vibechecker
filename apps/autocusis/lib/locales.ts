import { z } from "zod";

export const locales = z.enum(["en", "zh-HK"]);
export type Locale = z.infer<typeof locales>;
export const localeOf = (value: string | null | undefined): Locale =>
  value === "zh-HK" ? "zh-HK" : "en";
export const messages = async (locale: Locale) =>
  locale === "en"
    ? (await import("../messages/en.json")).default
    : (await import("../messages/zh-HK.json")).default;
