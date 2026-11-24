import { afterEach, expect, test, vi } from "vitest";
import { plannerOrigin, plannerSupabaseUrl } from "./provider.ts";

afterEach(() => vi.unstubAllEnvs());

test("uses HTTPS and supports loopback development", () => {
  vi.stubEnv("AUTOCUSIS_ORIGIN", "https://planner.example.test");
  vi.stubEnv("AUTOCUSIS_SUPABASE_URL", "http://127.0.0.1:54321");
  expect(plannerOrigin()).toBe("https://planner.example.test");
  expect(plannerSupabaseUrl()).toBe("http://127.0.0.1:54321/");
});

test("refuses insecure hosted origins before a browser session or database call", () => {
  vi.stubEnv("AUTOCUSIS_ORIGIN", "http://planner.example.test");
  vi.stubEnv("AUTOCUSIS_SUPABASE_URL", "http://database.example.test");
  expect(plannerOrigin).toThrow("Invalid planner endpoint");
  expect(plannerSupabaseUrl).toThrow("Invalid planner endpoint");
});
