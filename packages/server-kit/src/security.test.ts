import { afterEach, expect, it, vi } from "vitest";
import { deviceIdentity, verifyTurnstile } from "./security";

afterEach(() => {
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});

it("accepts a signed device identity only with its original signing secret", () => {
  vi.stubEnv("DETECTOR_TEST_SECRET", "d".repeat(32));
  vi.stubEnv("PLANNER_TEST_SECRET", "p".repeat(32));

  const device = deviceIdentity("DETECTOR_TEST_SECRET");
  expect(deviceIdentity("DETECTOR_TEST_SECRET", device.cookie)).toEqual(device);
  expect(deviceIdentity("PLANNER_TEST_SECRET", device.cookie).id).not.toBe(device.id);
});

it.each([
  ["planner_turn", "planner.example", true],
  ["quick_check", "planner.example", false],
  ["planner_turn", "detector.example", false],
])(
  "checks the action %s and host %s returned by Siteverify",
  async (action, hostname, accepted) => {
    vi.stubEnv("TURNSTILE_VERIFY_URL", "");
    vi.stubEnv("TURNSTILE_SECRET", "test-only");
    vi.stubEnv("TURNSTILE_HOSTNAMES", "planner.example");
    vi.stubGlobal("fetch", async () => Response.json({ success: true, action, hostname }));

    await expect(verifyTurnstile("test-token", "unknown", "planner_turn")).resolves.toBe(accepted);
  },
);
