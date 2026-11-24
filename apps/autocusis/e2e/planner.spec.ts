import AxeBuilder from "@axe-core/playwright";
import { expect, type Page, test } from "@playwright/test";
import pg from "pg";

const origin = "http://127.0.0.1:4337";

async function challengeScript(page: Page) {
  await page.route(
    "https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit",
    (route) =>
      route.fulfill({
        contentType: "application/javascript",
        body: `
      const widgets = new Map();
      window.turnstile = {
        render(container, options) {
          const id = crypto.randomUUID();
          const button = document.createElement("button");
          button.type = "button";
          button.textContent = options.language === "zh-tw" ? "完成安全驗證" : "Verify security";
          button.addEventListener("click", () => {
            button.hidden = true;
            options.callback(options.action + ":" + crypto.randomUUID());
          });
          container.append(button); widgets.set(id, button); return id;
        },
        reset(id) { widgets.get(id).hidden = false; },
        remove(id) { widgets.get(id)?.remove(); widgets.delete(id); }
      };
    `,
      }),
  );
}
async function signIn(page: Page, locale: "en" | "zh-HK" = "en") {
  await challengeScript(page);
  await page.goto(`/${locale}`);
  await page
    .getByRole("button", { name: locale === "en" ? "Verify security" : "完成安全驗證" })
    .click();
  await page
    .getByRole("button", { name: locale === "en" ? "Continue with Google" : "使用 Google 繼續" })
    .click();
  await expect(
    page.getByRole("heading", { name: locale === "en" ? "Before your first chat" : "開始對話前" }),
  ).toBeVisible();
  await expect(page.locator("html")).toHaveAttribute("lang", locale);
}
async function consent(page: Page, locale: "en" | "zh-HK" = "en") {
  await page
    .getByRole("button", { name: locale === "en" ? "Agree and open chat" : "同意並開始對話" })
    .click();
  await expect(
    page.getByRole("textbox", { name: locale === "en" ? "Message" : "訊息" }),
  ).toBeVisible();
}
async function ask(page: Page, prompt: string, locale: "en" | "zh-HK" = "en") {
  await page.getByRole("textbox", { name: locale === "en" ? "Message" : "訊息" }).fill(prompt);
  await page
    .getByRole("button", { name: locale === "en" ? "Verify security" : "完成安全驗證" })
    .click();
  await page.getByRole("button", { name: locale === "en" ? "Send" : "傳送", exact: true }).click();
}
async function accessible(page: Page) {
  const report = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"])
    .analyze();
  expect(
    report.violations.map(({ id, nodes }) => ({ id, nodes: nodes.map(({ target }) => target) })),
  ).toEqual([]);
}
function chatId(page: Page) {
  const id = new URL(page.url()).searchParams.get("conversation");
  expect(id).toMatch(/^[a-f0-9-]{36}$/);
  return id as string;
}
async function readDb(query: string, values: unknown[]) {
  const db = new pg.Client({ connectionString: process.env.AUTOCUSIS_TEST_DB_URL });
  await db.connect();
  try {
    return (await db.query(query, values)).rows;
  } finally {
    await db.end();
  }
}
const post = { headers: { origin, "content-type": "application/json" } };

test("Google PKCE, current consent, Turnstile, catalog validation and encrypted reload", async ({
  page,
}) => {
  await signIn(page);
  const cookies = await page.context().cookies(origin);
  expect(
    cookies.some(
      ({ name, httpOnly, sameSite }) =>
        name.startsWith("autocusis_session") && httpOnly && sameSite === "Lax",
    ),
  ).toBe(true);
  await expect(page.getByText(/processing in mainland China/)).toBeVisible();
  await expect(page.getByText("Unverified beta.", { exact: true })).toBeVisible();
  await expect(page.getByRole("link", { name: "Back to VibeChecker" })).toHaveAttribute(
    "href",
    "https://vibechecker.io/en",
  );
  await expect(page.getByRole("link", { name: "Source code (AGPL-3.0)" })).toHaveAttribute(
    "href",
    "https://source.example.test/autocusis",
  );
  await expect(
    page.getByRole("link", { name: /Catalog data from EagleZhen.*Nov 22, 2026/ }),
  ).toBeVisible();
  await expect(page.getByRole("textbox", { name: "Message" })).toHaveCount(0);
  await accessible(page);
  await page.getByRole("button", { name: "New chat" }).click();
  await expect(page).toHaveURL(/conversation=/);
  const id = chatId(page);
  const beforeConsent = await page.request.post("/api/turn", {
    ...post,
    data: {
      conversationId: id,
      requestId: crypto.randomUUID(),
      locale: "en",
      text: "Try without consent",
      turnstileToken: "invalid",
    },
  });
  expect(beforeConsent.status()).toBe(403);
  await expect(beforeConsent.json()).resolves.toEqual({ error: "consent_required" });
  await consent(page);
  const badChallenge = await page.request.post("/api/turn", {
    ...post,
    data: {
      conversationId: id,
      requestId: crypto.randomUUID(),
      locale: "en",
      text: "Try without challenge",
      turnstileToken: "invalid",
    },
  });
  await expect(badChallenge.json()).resolves.toEqual({ error: "turnstile_required" });
  await ask(
    page,
    "Help me build a timetable. Fixture Student. fixture-private@example.test 1155123456",
  );
  const timetable = page.getByRole("table", { name: "Timetable" });
  await expect(timetable.getByRole("cell", { name: "CSCI2100" })).toBeVisible();
  await expect(timetable.getByRole("cell", { name: "10:00–10:50" })).toBeVisible();
  await expect(page.getByText(/FAKE9999.*Unverified code/)).toBeVisible();
  await expect(page.getByText("fixture-private@example.test", { exact: false })).toHaveCount(0);
  const persisted = await readDb(
    "select envelope from cusis.encrypted_turns where conversation_id=$1",
    [id],
  );
  expect(persisted).toHaveLength(1);
  expect(persisted[0].envelope).toMatchObject({
    version: 1,
    key: expect.any(String),
    content: expect.any(String),
  });
  expect(JSON.stringify(persisted)).not.toContain("Help me build a timetable");
  expect(JSON.stringify(persisted)).not.toContain("FAKE9999");
  const records = await readDb(
    "select a.version,a.accepted_at from cusis.agent_consents a join cusis.conversations c on c.owner_id=a.owner_id where c.id=$1",
    [id],
  );
  expect(records[0]).toMatchObject({ version: "2026-11-24", accepted_at: expect.any(Date) });
  await page.reload();
  await expect(timetable.getByRole("cell", { name: "CSCI2100" })).toBeVisible();
  await expect(page.getByText(/FAKE9999.*Unverified code/)).toBeVisible();
  await accessible(page);
});

test("Traditional Chinese on a phone with reduced motion and both privacy notices", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.emulateMedia({ reducedMotion: "reduce" });
  await signIn(page, "zh-HK");
  await expect(page.getByText("未經核實的測試版。", { exact: true })).toBeVisible();
  await expect(page.getByRole("link", { name: "返回 VibeChecker" })).toHaveAttribute(
    "href",
    "https://vibechecker.io/zh-HK",
  );
  await consent(page, "zh-HK");
  await ask(page, "幫我編排時間表", "zh-HK");
  await expect(page.getByRole("table", { name: "時間表" })).toBeVisible();
  await expect(page.getByText(/CSCI2100 可加入時間表/)).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  await accessible(page);
  await page.getByRole("link", { name: "私隱", exact: true }).last().click();
  await expect(page.getByRole("heading", { name: "AutoCUSIS 私隱" })).toBeVisible();
  await expect(page.getByText(/在中國內地處理/)).toBeVisible();
  await accessible(page);
  await page.getByRole("link", { name: "English" }).click();
  await expect(page.locator("html")).toHaveAttribute("lang", "en");
  await expect(page.getByRole("heading", { name: "AutoCUSIS privacy" })).toBeVisible();
  await accessible(page);
});

test("completed courses are validated and confirmed before the degree and audit views", async ({
  page,
}) => {
  await signIn(page);
  await consent(page);
  await page.getByText("Student profile", { exact: true }).click();
  await page.getByRole("combobox", { name: "Programme", exact: true }).selectOption("csci");
  await page.getByRole("combobox", { name: "Intake", exact: true }).selectOption("2026-27");
  await page.getByRole("combobox", { name: "College", exact: true }).selectOption("new-asia");
  await page.getByLabel("Completed courses", { exact: true }).fill("CSCI9999");
  await page.getByRole("button", { name: "Review profile" }).click();
  await expect(page.getByRole("alert").filter({ hasText: "Check the course codes" })).toBeVisible();
  await page.getByLabel("Completed courses", { exact: true }).fill("CSCI 1130\nCSCI3100 3");
  const sent = page.waitForRequest(
    (req) => req.url().endsWith("/api/planner") && req.method() === "POST",
  );
  await page.getByRole("button", { name: "Review profile" }).click();
  expect((await sent).postDataJSON().profile.completed).toEqual([
    { code: "CSCI1130", units: null },
    { code: "CSCI3100", units: 3 },
  ]);
  const proposal = page.getByRole("region", { name: "Update student profile" });
  await expect(proposal.getByText("CSCI1130", { exact: true })).toBeVisible();
  const id = chatId(page);
  let state = await readDb(
    "select s.profile from cusis.planner_state s join cusis.conversations c on c.owner_id=s.owner_id where c.id=$1",
    [id],
  );
  expect(state[0].profile).toBeNull();
  await accessible(page);
  await proposal.getByRole("button", { name: "Approve" }).click();
  await expect(page.getByRole("status").filter({ hasText: "Change approved." })).toBeVisible();
  state = await readDb(
    "select s.profile from cusis.planner_state s join cusis.conversations c on c.owner_id=s.owner_id where c.id=$1",
    [id],
  );
  expect(state[0].profile.completed).toMatchObject([
    { code: "CSCI1130", units: 3 },
    { code: "CSCI3100", units: 3 },
  ]);
  await ask(page, "Help me plan my degree");
  await page.getByRole("button", { name: "Terms", exact: true }).click();
  await expect(page.getByRole("heading", { name: /2026.*Term 1/ })).toBeVisible();
  await expect(page.getByText(/Unverified draft requirements/).first()).toBeVisible();
  await page.getByRole("button", { name: "Requirements", exact: true }).click();
  await expect(page.getByRole("link", { name: "Read requirement source" }).first()).toBeVisible();
  await accessible(page);
  await page.getByText("Manage data", { exact: true }).click();
  await page.getByRole("button", { name: "Delete saved profile" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Confirm" }).click();
  await expect(page.getByText("Data deleted.", { exact: true })).toBeVisible();
  await expect(page.getByText("Help me plan my degree", { exact: true })).toBeVisible();
  expect(
    await readDb(
      "select s.profile from cusis.planner_state s join cusis.conversations c on c.owner_id=s.owner_id where c.id=$1",
      [id],
    ),
  ).toEqual([{ profile: null }]);
});

test("constraint removal and plan saves go through explicit review", async ({ page }) => {
  await signIn(page);
  await consent(page);
  await ask(page, "Keep Mondays free");
  await expect(page.getByRole("region", { name: "Change saved constraints" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Review removal of Mon off" })).toHaveCount(0);
  await page.getByRole("button", { name: "Approve" }).click();
  const chip = page.getByRole("button", { name: "Review removal of Mon off" });
  await expect(chip).toBeVisible();
  await chip.click();
  await page.getByRole("button", { name: "Decline" }).click();
  await expect(chip).toBeVisible();
  await chip.click();
  await page.getByRole("button", { name: "Approve" }).click();
  await expect(chip).toHaveCount(0);
  await ask(page, "Please save timetable");
  await expect(page.getByRole("region", { name: "Save this plan" })).toBeVisible();
  const id = chatId(page);
  const saved = () =>
    readDb(
      "select s.proposal_id from cusis.saved_plans s join cusis.write_proposals p on p.id=s.proposal_id join cusis.turns t on t.id=p.turn_id where t.conversation_id=$1",
      [id],
    );
  expect(await saved()).toEqual([]);
  await page.reload();
  const review = page.getByRole("region", { name: "Save this plan" });
  await expect(review).toBeVisible();
  await review.getByText("Preview the plan to save").click();
  await expect(review.getByRole("cell", { name: "CSCI2100" })).toBeVisible();
  await review.getByRole("button", { name: "Approve" }).click();
  await expect(page.getByText("Change approved.", { exact: true })).toBeVisible();
  expect(await saved()).toHaveLength(1);
});

test("owner-only history, reversible consent and confirmed deletion", async ({ page, browser }) => {
  await signIn(page);
  await consent(page);
  await ask(page, "Look up CSCI2100");
  await expect(page.getByText("Here are the CUHK course details.")).toBeVisible();
  await expect(page.getByText(/offered in term 2610/)).toBeVisible();
  await expect(page.getByText("Unverified code", { exact: true })).toHaveCount(0);
  const id = chatId(page);
  const another = await browser.newContext();
  try {
    const other = await another.newPage();
    await signIn(other);
    expect((await other.request.get(`/api/planner?conversation=${id}`)).status()).toBe(404);
    await other.request.post("/api/planner", {
      ...post,
      data: { action: "deleteHistory", conversationId: id },
    });
    expect(
      await readDb("select turn_id from cusis.encrypted_turns where conversation_id=$1", [id]),
    ).toHaveLength(1);
  } finally {
    await another.close();
  }
  await page.getByText("Manage data", { exact: true }).click();
  await page.getByRole("button", { name: "Withdraw DeepSeek consent" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Confirm" }).click();
  await expect(page.getByRole("heading", { name: "Before your first chat" })).toBeVisible();
  await expect(page.getByText("Here are the CUHK course details.")).toBeVisible();
  await consent(page);
  if (!(await page.getByRole("button", { name: "Delete this chat", exact: true }).isVisible())) {
    await page.getByText("Manage data", { exact: true }).click();
  }
  await page.getByRole("button", { name: "Delete this chat", exact: true }).click();
  const dialog = page.getByRole("dialog", { name: "Delete this chat?" });
  await expect(dialog).toBeVisible();
  await expect(dialog.getByRole("button", { name: "Cancel" })).toBeFocused();
  await accessible(page);
  await page.keyboard.press("Escape");
  await expect(dialog).toHaveCount(0);
  await expect(page.getByText("Here are the CUHK course details.")).toBeVisible();
  await page.getByRole("button", { name: "Delete this chat", exact: true }).click();
  await dialog.getByRole("button", { name: "Confirm" }).click();
  await expect(page.getByText("Data deleted.", { exact: true })).toBeVisible();
  expect(
    await readDb("select turn_id from cusis.encrypted_turns where conversation_id=$1", [id]),
  ).toEqual([]);
  expect(
    await readDb("select actual_tokens from cusis.turns where conversation_id=$1", [id]),
  ).toEqual([{ actual_tokens: 240 }]);
  expect((await page.request.get(`/api/planner?conversation=${id}`)).status()).toBe(404);
  await page.getByRole("button", { name: "New chat" }).click();
  await expect(page).toHaveURL(/conversation=/);
  const next = chatId(page);
  expect(next).not.toBe(id);
  if (!(await page.getByRole("button", { name: "Delete all chats" }).isVisible())) {
    await page.getByText("Manage data", { exact: true }).click();
  }
  await page.getByRole("button", { name: "Delete all chats" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Confirm" }).click();
  await expect(page.getByRole("combobox", { name: "Chats" })).toHaveValue("");
  expect((await page.request.get(`/api/planner?conversation=${next}`)).status()).toBe(404);
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page.getByRole("heading", { name: "Sign in to start planning" })).toBeVisible();
});

test("keyboard reaches the workspace from the skip link", async ({ page }) => {
  await challengeScript(page);
  await page.goto("/en");
  await expect(page.getByRole("heading", { name: "Sign in to start planning" })).toBeVisible();
  await page.keyboard.press("Tab");
  await expect(page.getByRole("link", { name: "Skip to workspace" })).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("main")).toBeFocused();
  await accessible(page);
});
