import { expect, test } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

test.describe.configure({ mode: "serial" });

test.beforeEach(async ({ page }) => {
  await page.route("https://challenges.cloudflare.com/turnstile/v0/api.js**", (route) =>
    route.fulfill({
      contentType: "application/javascript",
      body: `window.turnstile={render(el,o){o.callback(o.action==="deep_check"?"browser-deep-token":o.action==="auth_check"?"auth-test-token":"browser-test-token");return "widget"},remove(){}}`,
    }),
  );
});

test("unified studio navigation, dual-gear lecture preview, demand voting and narrow zh-HK layout", async ({
  page,
}) => {
  await page.goto("/en");
  await page.getByRole("link", { name: /Spaceship/ }).click();
  await expect(page.getByRole("heading", { name: "Spaceship Guided Writing" })).toBeVisible();
  expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);

  await page.getByRole("link", { name: /AutoCUSIS/ }).click();
  await expect(page.getByRole("heading", { name: "AutoCUSIS", exact: true })).toBeVisible();
  expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);

  await page.getByRole("link", { name: /Lecture & Brainrot/ }).click();
  await expect(page).toHaveURL(/\/en\/lecture$/);
  await expect(page.getByRole("heading", { name: "Lecture & Brainrot Studio" })).toBeVisible();
  await expect(async () => {
    await page.getByRole("button", { name: "Brainrot Cut (Obsidian)" }).click();
    await expect(page.getByRole("heading", { name: "9:16 Vertical Study Forge" })).toBeVisible({ timeout: 500 });
  }).toPass();
  expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);

  const feedbackCard = page.getByRole("region", { name: "9:16 Manim & Brainrot Studio" });
  await feedbackCard.getByRole("button", { name: "Would pay" }).click();
  await expect(feedbackCard.getByRole("status")).toContainText("1 would pay");

  await page.setViewportSize({ width: 360, height: 740 });
  for (const path of ["/zh-HK/spaceship", "/zh-HK/lecture", "/zh-HK/autocusis"]) {
    await page.goto(path);
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth),
    ).toBe(true);
    expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
  }
});

test("gates /admin behind role, mints invite, redeems for unlimited alpha and updates flags", async ({
  page,
  request,
}) => {
  // Anonymous users receive 404 on /admin and 403 on /api/admin/overview
  const anonPage = await page.goto("/en/admin");
  expect(anonPage?.status()).toBe(404);
  expect((await page.request.get("/api/admin/overview")).status()).toBe(403);

  async function signIn(email: string) {
    await page.goto("/en/history");
    await page.getByLabel("Email address").fill(email);
    await page.getByRole("button", { name: "Email me a sign-in link" }).click();
    await expect(page.getByText(/Check your inbox/)).toBeVisible();
    const link = await (
      await request.get("http://127.0.0.1:4328/inbox?email=" + encodeURIComponent(email))
    ).json();
    await page.goto(link);
    await expect(page.getByRole("button", { name: "Sign out" })).toBeVisible();
  }

  const adminEmail = `admin-${Date.now()}@example.test`;
  await signIn(adminEmail);

  // Regular user still gets 404 on /en/admin
  expect((await page.goto("/en/admin"))?.status()).toBe(404);

  // Promote via test harness (equivalent to manual SQL bootstrap)
  const promo = await request.get(
    `http://127.0.0.1:4328/promote-admin?email=${encodeURIComponent(adminEmail)}&role=admin`,
  );
  expect(promo.ok()).toBe(true);

  await page.goto("/en/admin");
  await expect(page.getByRole("heading", { name: "Operations & Alpha Control" })).toBeVisible();
  expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);

  // Mint an invite code
  await page.locator("#invite-code-input").fill("CUHK-ALPHA-99");
  await page.locator("#invite-label-input").fill("Pilot");
  await page.getByRole("button", { name: "Mint invite" }).click();
  await expect(page.getByText("CUHK-ALPHA-99 (Pilot)")).toBeVisible();

  // Toggle a boolean flag off and restore it so other specs stay unaffected
  const flagRow = page.locator(".flag-row").filter({ hasText: "coach_enabled" });
  await flagRow.getByRole("button").click();
  await expect(page.getByText("Flag updated.")).toBeVisible();
  await flagRow.getByRole("button").click();
  await expect(flagRow.getByRole("button")).toContainText("true");

  // Sign out and sign in as a fresh student tester, then redeem CUHK-ALPHA-99
  await page.goto("/en/history");
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page.getByLabel("Email address")).toBeVisible();

  const testerEmail = `tester-${Date.now()}@example.test`;
  await signIn(testerEmail);
  await page.locator("#alpha-invite-code").fill("CUHK-ALPHA-99");
  await page.getByRole("button", { name: "Redeem code" }).click();
  await expect(page.getByText("Invite redeemed. Unlimited access is now active.")).toBeVisible();
  await expect(page.getByText("Unlimited Alpha", { exact: true })).toBeVisible();

  // Confirm Unlimited Alpha badge appears on Writing Check home
  await page.goto("/en");
  await expect(page.getByText("Unlimited Alpha · no daily cap")).toBeVisible();
});

test("Phase 1 onboarding sample, calibrated readout, opt-in rhetorical coach and rewrite flow", async ({
  page,
  request,
}) => {
  await page.goto("/en");
  const initialCalls = (await (await request.get("http://127.0.0.1:4328/coach-calls")).json()).count;

  // One-click academic sample fills >= 300 words so both Quick and Deep checks run cleanly
  await page.getByRole("button", { name: "Load sample essay" }).click();
  await expect(page.getByText(/3[1-9]\d words/)).toBeVisible();

  await page.getByRole("radio", { name: /Deep check/ }).check();
  await page.getByRole("button", { name: "Check my essay" }).click();

  await expect(page.getByTestId("gauge-value")).toHaveText("62");
  await expect(page.getByText("0 · Human-typical")).toBeVisible();
  await expect(page.getByText("100 · AI-typical")).toBeVisible();
  await expect(page.getByText(/90% calibrated interval/)).toBeVisible();

  // Confirm Rhetorical Coach never fires automatically during scoring
  const afterScoreCalls = (await (await request.get("http://127.0.0.1:4328/coach-calls")).json()).count;
  expect(afterScoreCalls).toBe(initialCalls);

  // Select a sentence from the heatmap and launch Rhetorical Coach
  const map = page.getByRole("region", { name: "Sentence heatmap" });
  const firstMarker = map.locator(".sentence-marker").first();
  const sentenceText = await firstMarker.innerText();
  await firstMarker.click();
  await map.getByRole("button", { name: "Coach this sentence" }).click();

  await expect(page.getByText("Loaded Sentence 1 from heatmap")).toBeVisible();
  await expect(page.getByLabel("Excerpt to review")).toHaveValue(sentenceText);

  await page.getByRole("button", { name: "Run rhetorical lint" }).click();
  await expect(page.getByRole("heading", { name: "Rhetorical findings" })).toBeVisible();
  await expect(page.getByText("Abstract subject")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Your evidence check" })).toBeVisible();
  expect((await (await request.get("http://127.0.0.1:4328/coach-calls")).json()).count).toBe(
    initialCalls + 1,
  );
  expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);

  // Applying a rewrite updates the draft and returns cleanly to edit view
  await page.getByRole("button", { name: "Apply to draft" }).first().click();
  await expect(page.getByRole("textbox", { name: "Your essay" })).toHaveValue(
    /Before morning rush hour began, the café table already held three marked transit maps\./,
  );

  // Clear device check before verifying narrow 360px zh-HK fresh flow
  await page.getByRole("button", { name: "Forget on this device" }).click();
  await expect(page.getByRole("textbox", { name: "Your essay" })).toBeEmpty();

  // Check narrow 360px zh-HK Quick flow (onboarding + results + coach) has zero overflow or a11y bugs
  await page.setViewportSize({ width: 360, height: 740 });
  await page.goto("/zh-HK", { waitUntil: "networkidle" });
  await page.getByRole("button", { name: "載入範例文章" }).click();
  await page.getByRole("button", { name: "檢測我的文章" }).click();
  await expect(page.getByTestId("gauge-value")).toHaveText("62");
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth),
  ).toBe(true);
  expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
});

test("Phase 2 live Spaceship steering, phrase locking, branch acceptance and Writing Check handoff", async ({
  page,
  request,
}) => {
  await page.goto("/en/spaceship");
  await expect(page.getByRole("heading", { name: "Spaceship Guided Writing" })).toBeVisible();
  const initialCalls = (await (await request.get("http://127.0.0.1:4328/spaceship-calls")).json()).count;

  // Boost sentence weight and lock a custom anchor phrase
  await page.getByRole("button", { name: "Increase weight for sentence 1" }).click();
  await page.getByPlaceholder("e.g. municipal grid").fill("municipal grid");
  await page.getByRole("button", { name: "Add", exact: true }).click();
  await expect(page.locator(".lock-chip").filter({ hasText: "municipal grid" })).toBeVisible();

  // Pick a steering preset and confirm generation is strictly opt-in before click
  await page.getByRole("button", { name: "Journal Tight" }).click();
  expect((await (await request.get("http://127.0.0.1:4328/spaceship-calls")).json()).count).toBe(
    initialCalls,
  );

  await page.getByRole("button", { name: "Generate 3 branches" }).click();
  await expect(page.getByRole("heading", { name: "Speculative continuations" })).toBeVisible();
  expect((await (await request.get("http://127.0.0.1:4328/spaceship-calls")).json()).count).toBe(
    initialCalls + 1,
  );
  expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);

  // Select Branch 2, accept into draft, undo, then accept cleanly
  await page.getByRole("button", { name: /Branch 2:/ }).click();
  await expect(page.locator(".speculative-tail")).toContainText("metered feeder schedules");
  await expect(page.locator(".branch-move")).toContainText("empirical");
  await page.getByRole("button", { name: "Accept into draft" }).click();
  await expect(page.getByLabel("Working draft")).toHaveValue(/municipal grid bottlenecks/);
  await page.getByRole("button", { name: "Undo last accept" }).click();
  await expect(page.getByLabel("Working draft")).not.toHaveValue(/municipal grid bottlenecks/);

  // Send draft to Writing Check
  await page.getByRole("button", { name: "Send draft to Writing Check" }).click();
  await expect(page).toHaveURL(/\/en$/);
  await expect(page.getByRole("textbox", { name: "Your essay" })).toHaveValue(/epistemic friction/);

  // Check narrow 360px zh-HK Spaceship layout has zero horizontal overflow or a11y bugs
  await page.setViewportSize({ width: 360, height: 740 });
  await page.goto("/zh-HK/spaceship");
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth),
  ).toBe(true);
  expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
});

test("Phase 3 interactive Lecture Studio generation, storyboard scrubbing and deterministic AutoCUSIS solver", async ({
  page,
  request,
}) => {
  // Lecture & Brainrot Dual-Gear Studio: opt-in generation + 9:16 storyboard scrubbing
  await page.goto("/en/lecture");
  await expect(page.getByRole("heading", { name: "Lecture & Brainrot Studio" })).toBeVisible();
  const initialCalls = (await (await request.get("http://127.0.0.1:4328/lecture-calls")).json()).count;

  await page.getByRole("button", { name: "Generate notes & storyboard" }).click();
  await expect(page.getByRole("heading", { name: /Amortized Analysis Clean Notes/ })).toBeVisible();
  expect((await (await request.get("http://127.0.0.1:4328/lecture-calls")).json()).count).toBe(
    initialCalls + 1,
  );
  expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);

  await page.getByRole("button", { name: "Brainrot Cut (Obsidian)" }).click();
  await expect(page.getByRole("heading", { name: "9:16 Vertical Study Forge" })).toBeVisible();
  await page.getByRole("button", { name: /Scene 2:/ }).click();
  await expect(page.locator(".phone-bottom")).toContainText("PHI STORED CREDIT");
  expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);

  // Deterministic AutoCUSIS Solver: prerequisite gating + Friday morning time blocking
  await page.goto("/en/autocusis");
  await expect(page.getByRole("heading", { name: "AutoCUSIS", exact: true })).toBeVisible();
  await expect(page.locator(".tt-grid")).toContainText("CSCI3100-A");

  // Toggle CSCI2100 off in Completed prerequisites -> CSCI3100 is deterministically blocked
  await page.locator(".chat-pane").getByRole("button", { name: "CSCI2100", exact: true }).click();
  await expect(page.getByRole("status").filter({ hasText: "CSCI3100 blocked: complete CSCI2100 first." })).toBeVisible();

  // Restore CSCI2100 -> timetable solves cleanly again
  await page.locator(".chat-pane").getByRole("button", { name: "CSCI2100", exact: true }).click();
  await expect(page.locator(".tt-grid")).toContainText("CSCI3100-A");
  expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);

  // Check narrow 360px zh-HK Lecture & AutoCUSIS pages
  await page.setViewportSize({ width: 360, height: 740 });
  for (const path of ["/zh-HK/lecture", "/zh-HK/autocusis"]) {
    await page.goto(path, { waitUntil: "networkidle" });
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth),
    ).toBe(true);
    expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
  }
});

test("Phase 4 editable 9:16 storyboard, AutoCUSIS two-term sequencing and schema v3 catalog import", async ({
  page,
}) => {
  // Lecture Gear 2: editable visual + captions update 9:16 phone frame live, WebM export available
  await page.goto("/en/lecture");
  await page.getByRole("button", { name: "Brainrot Cut (Obsidian)" }).click();
  await expect(page.getByRole("heading", { name: "9:16 Vertical Study Forge" })).toBeVisible();

  await page.getByLabel("Formula / Visual expression").fill("Phi(D) = 2s - c >= 0");
  await page.getByLabel("Top caption banner").fill("AMORTIZED CREDIT BANK");
  await expect(page.locator(".phone-top")).toContainText("Phi(D) = 2s - c >= 0");
  await expect(page.locator(".phone-bottom")).toContainText("AMORTIZED CREDIT BANK");
  await expect(page.getByRole("button", { name: "Export 9:16 Video (.webm)" })).toBeEnabled();
  expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);

  // AutoCUSIS: two-term sequencing automatically places CSCI2100 in Term 1 before CSCI3100 in Term 2
  await page.goto("/en/autocusis");
  await page.locator(".chat-pane").getByRole("button", { name: "CSCI2100", exact: true }).click();
  await page.getByRole("button", { name: "2-Term Sequence" }).click();
  await expect(page.getByText("Auto-sequenced prerequisite for Term 2")).toBeVisible();
  await expect(page.locator(".two-term-grid")).toContainText("CSCI2100-A");
  await expect(page.locator(".two-term-grid")).toContainText("CSCI3100");
  expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);

  // Import custom EagleZhen schema_version: 3 snapshot and confirm explicit Check manually surfacing
  const snapshotV3 = {
    schema_version: 3,
    courses: [
      {
        code: "MATH2010",
        title: "Advanced Calculus I",
        units: 3,
        category: "foundation",
        enrollment_requirement: "MATH1010 or permission of instructor",
        sections: [
          {
            label: "A-LEC (7001)",
            instructor: "Dr. Leung",
            meetings: [{ time: "Tu/Th 12:30PM - 2:15PM @ SC L1" }],
          },
        ],
      },
    ],
  };
  await page.locator('input[type="file"]').setInputFiles({
    name: "cuhk-v3.json",
    mimeType: "application/json",
    buffer: Buffer.from(JSON.stringify(snapshotV3)),
  });
  await expect(page.getByText(/Loaded 1 courses from v3 snapshot/)).toBeVisible();
  await expect(page.getByText("MATH2010 — Check manually: permission of instructor")).toBeVisible();
  expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);

  // Check narrow 360px zh-HK Phase 4 views have zero horizontal overflow
  await page.setViewportSize({ width: 360, height: 740 });
  await page.goto("/zh-HK/lecture", { waitUntil: "networkidle" });
  await page.getByRole("button", { name: "Brainrot 剪輯（深黑工作室）" }).click();
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth),
  ).toBe(true);
  await page.goto("/zh-HK/autocusis", { waitUntil: "networkidle" });
  await page.getByRole("button", { name: "雙學期連續規劃" }).click();
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth),
  ).toBe(true);
});
