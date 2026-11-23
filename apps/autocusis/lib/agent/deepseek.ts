import { createDeepSeek } from "@ai-sdk/deepseek";
import { env, keyedDigest } from "@vibechecker/server-kit";
import { setTimeout as delay } from "node:timers/promises";

export const maxSteps = 8;
export const maxRequestBytes = 24_000;
export const maxOutputTokens = 768;
export const turnReservation = maxSteps * (maxRequestBytes + maxOutputTokens);

export function deepSeekTransport(
  fetcher: typeof fetch = fetch,
  random: () => number = Math.random,
): typeof fetch {
  return async (request, init) => {
    if (typeof init?.body !== "string" || Buffer.byteLength(init.body) > maxRequestBytes) {
      throw new Error("Planner provider request exceeds its limit");
    }
    for (let attempt = 0; ; attempt++) {
      init.signal?.throwIfAborted();
      const response = await fetcher(request, { ...init, redirect: "error", cache: "no-store" });
      if (response.status !== 429 || attempt === 2) return response;
      await response.body?.cancel();
      const backoff = (attempt + 1) * (150 + Math.floor(random() * 150));
      await delay(backoff, undefined, { signal: init.signal ?? undefined });
    }
  };
}

export function plannerDeepSeek(fetcher?: typeof fetch) {
  const provider = createDeepSeek({
    apiKey: env("AUTOCUSIS_DEEPSEEK_API_KEY"),
    baseURL: "https://api.deepseek.com/beta",
    fetch: deepSeekTransport(fetcher),
  });
  return provider(process.env.AUTOCUSIS_DEEPSEEK_MODEL?.trim() || "deepseek-flash");
}

export function providerUserId(owner: string) {
  return keyedDigest("AUTOCUSIS_DEEPSEEK_USER_SECRET", "autocusis-deepseek", owner);
}
