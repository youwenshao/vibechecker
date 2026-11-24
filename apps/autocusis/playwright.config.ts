import { createHmac } from "node:crypto";
import { defineConfig } from "@playwright/test";

const app = "http://127.0.0.1:4337";
const mock = "http://127.0.0.1:4338";
const secret = process.env.AUTOCUSIS_TEST_JWT_SECRET ?? "local-fixture-unused-without-launcher";
function jwt(role: string) {
  const encode = (value: object) => Buffer.from(JSON.stringify(value)).toString("base64url");
  const body = `${encode({ alg: "HS256", typ: "JWT" })}.${encode({ role })}`;
  return `${body}.${createHmac("sha256", secret).update(body).digest("base64url")}`;
}
const env = {
  NEXT_PUBLIC_CORRESPONDING_SOURCE_URL: "https://source.example.test/autocusis",
  AUTOCUSIS_E2E_BUILD: "1",
  AUTOCUSIS_ORIGIN: app,
  AUTOCUSIS_E2E_MOCK_ORIGIN: mock,
  AUTOCUSIS_SUPABASE_URL: mock,
  AUTOCUSIS_SUPABASE_PUBLISHABLE_KEY: jwt("anon"),
  AUTOCUSIS_SUPABASE_SECRET_KEY: jwt("service_role"),
  AUTOCUSIS_CONSENT_VERSION: "2026-11-24",
  AUTOCUSIS_TURNSTILE_SITE_KEY: "local-browser-sitekey",
  AUTOCUSIS_TURNSTILE_SECRET: "local-browser-test-only",
  AUTOCUSIS_DEEPSEEK_API_KEY: "local-browser-fixture",
  AUTOCUSIS_DEEPSEEK_USER_SECRET: "local-browser-fixture-pseudonym-key",
  AUTOCUSIS_HISTORY_KEK: Buffer.alloc(32, 7).toString("base64"),
  AUTOCUSIS_GLOBAL_TURN_LIMIT: "10",
  AUTOCUSIS_UNVERIFIED_BETA: "1",
  NEXT_TELEMETRY_DISABLED: "1",
};

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: true,
  workers: 2,
  timeout: 45_000,
  forbidOnly: Boolean(process.env.CI),
  use: { baseURL: app, browserName: "chromium" },
  webServer: [
    { command: "node e2e/mock-upstreams.mjs", url: `${mock}/health`, env, timeout: 30_000 },
    {
      command: "pnpm build && pnpm start -H 127.0.0.1 -p 4337",
      url: `${app}/en`,
      env,
      timeout: 180_000,
    },
  ],
});
