import { createClient } from "@supabase/supabase-js";
import { env } from "@vibechecker/server-kit";

function plannerEndpoint(name: "AUTOCUSIS_ORIGIN" | "AUTOCUSIS_SUPABASE_URL") {
  const url = new URL(env(name));
  const local = ["localhost", "127.0.0.1", "[::1]"].includes(url.hostname);
  if (
    url.username ||
    url.password ||
    (url.protocol !== "https:" && !(local && url.protocol === "http:"))
  ) {
    throw new Error(`Invalid planner endpoint for ${name}`);
  }
  return url;
}
export function plannerOrigin() {
  return plannerEndpoint("AUTOCUSIS_ORIGIN").origin;
}
export function plannerSupabaseUrl() {
  return plannerEndpoint("AUTOCUSIS_SUPABASE_URL").href;
}
export function consentVersion() {
  return env("AUTOCUSIS_CONSENT_VERSION");
}

export function plannerUnverifiedBeta() {
  return process.env.AUTOCUSIS_UNVERIFIED_BETA === "1";
}
export function serverFetch(input: RequestInfo | URL, init?: RequestInit) {
  const timeout = AbortSignal.timeout(8000);
  const signal = init?.signal ? AbortSignal.any([timeout, init.signal]) : timeout;
  return fetch(input, { ...init, signal, cache: "no-store", redirect: "error" });
}
export function plannerDatabase() {
  return createClient(plannerSupabaseUrl(), env("AUTOCUSIS_SUPABASE_SECRET_KEY"), {
    auth: { persistSession: false, autoRefreshToken: false, detectSessionInUrl: false },
    global: { fetch: serverFetch },
  });
}

function mockOrigin() {
  const value = process.env.AUTOCUSIS_E2E_MOCK_ORIGIN;
  if (!value) return;
  const mock = new URL(value);
  const app = new URL(plannerOrigin());
  if (
    process.env.VERCEL ||
    process.env.AUTOCUSIS_E2E_BUILD !== "1" ||
    app.hostname !== "127.0.0.1" ||
    mock.hostname !== "127.0.0.1" ||
    app.protocol !== "http:" ||
    mock.protocol !== "http:" ||
    mock.origin !== value
  ) {
    throw new Error("Invalid local test configuration");
  }
  return mock.origin;
}

export function testModelFetch(): typeof fetch | undefined {
  const origin = mockOrigin();
  if (origin) return (_input, init) => fetch(new URL("/deepseek/chat/completions", origin), init);
}

export async function verifyPlannerChallenge(
  token: string,
  action: "autocusis_turn" | "autocusis_auth",
  signal?: AbortSignal,
) {
  const mock = mockOrigin();
  const response = await serverFetch(
    mock
      ? new URL("/siteverify", mock)
      : "https://challenges.cloudflare.com/turnstile/v0/siteverify",
    {
      method: "POST",
      body: new URLSearchParams({ secret: env("AUTOCUSIS_TURNSTILE_SECRET"), response: token }),
      signal,
    },
  );
  if (!response.ok) throw new Error("Planner verification unavailable");
  const check = await response.json();
  return (
    check.success === true &&
    check.action === action &&
    check.hostname === new URL(plannerOrigin()).hostname
  );
}
