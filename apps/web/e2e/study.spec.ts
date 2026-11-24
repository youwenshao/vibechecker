import { expect, test, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { readFile } from "node:fs/promises";
import { randomUUID } from "node:crypto";

const mock = "http://127.0.0.1:4328";
const origin = "http://127.0.0.1:4327";

async function verification(page: Page) {
  await page.route("https://challenges.cloudflare.com/turnstile/v0/api.js**", (route) =>
    route.fulfill({
      contentType: "application/javascript",
      body: "window.turnstile={render(el,o){o.callback(o.action==='auth_check'?'auth-test-token':'study-test-token');return 'widget'},remove(){}}",
    }),
  );
}

async function signIn(page: Page) {
  await verification(page);
  await page.goto("/en/history");
  await page.getByRole("button", { name: /Google/ }).click();
  await expect(page.getByRole("button", { name: "Sign out" })).toBeVisible();
  const account = await (await page.request.get("/api/account")).json();
  return account.owner as string;
}

test("reviews and edits a lecture storyboard, streams progress and downloads as the owner", async ({ page, browser, request }) => {
  test.setTimeout(55_000);
  const owner = await signIn(page);
  const { id: lecture } = await (await request.post(mock + "/study-test/seed-lecture", { data: { owner } })).json();
  await page.goto("/en/videos");
  await page.getByRole("radio", { name: "Saved lecture" }).check();
  await page.getByLabel("Lecture transcript").selectOption(lecture);
  await page.getByLabel(/I have permission/).check();
  await page.getByRole("button", { name: "Draft storyboard" }).click();
  await expect(page.getByRole("heading", { name: "Frequencies and waves" })).toBeVisible();
  const narration = page.getByLabel("Scene 1 narration");
  await expect(narration).toHaveValue("Fourier transforms describe frequencies.");
  await narration.fill("Fourier transforms resolve a signal into its frequencies.");
  expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
  const render = page.getByRole("button", { name: "Render video" });
  await expect(render).toBeDisabled();
  await expect(page.getByText(/ElevenLabs receives the reviewed narration/)).toBeVisible();
  await page.getByLabel(/I approve this narration processing/).check();
  await render.click();
  await expect(page.getByRole("status").filter({ hasText: "Synthesizing narration" })).toBeVisible();
  const id = page.url().split("/").at(-1);
  const accepted = await (await request.get(mock + "/study-test/accepted?id=" + id)).json();
  expect(accepted.narration).toBe("Fourier transforms resolve a signal into its frequencies.");
  expect(accepted.narrator).toBe("elevenlabs");
  await request.post(mock + "/study-test/finish", { data: { id } });
  await expect(page.getByRole("heading", { name: "Your video is ready" })).toBeVisible();
  const completed = await page.request.get("/api/videos/" + id + "/events");
  const stream = await completed.text();
  expect(completed.status()).toBe(200);
  expect(stream).not.toContain("Fourier");
  expect(stream).toContain('"type":"done"');
  const start = page.waitForEvent("download");
  await page.getByRole("button", { name: "Download MP4" }).click();
  const file = await start;
  expect(file.suggestedFilename()).toBe("study-video.mp4");
  expect(await readFile(await file.path(), "utf8")).toBe("mock-mp4");

  const visitor = await browser.newPage();
  await signIn(visitor);
  expect((await visitor.request.get(origin + "/api/videos/" + id + "?download=1")).status()).toBe(404);
  const foreign = await visitor.request.post(origin + "/api/videos", { headers: { origin }, data: {
    action: "draft", draftId: randomUUID(), locale: "en", source: { kind: "transcript", id: lecture },
    permission: true, turnstileToken: "study-test-token",
  } });
  expect(foreign.status()).toBe(404);
  await visitor.close();
  await page.getByRole("button", { name: "Delete video" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Delete video" }).click();
  await expect(page.getByRole("heading", { name: "Your videos" })).toBeVisible();
  expect((await page.request.get("/api/videos/" + id + "?download=1")).status()).toBe(404);
});

test("supports the Hong Kong editor and refuses unauthenticated or over-quota drafts", async ({ page }) => {
  await page.setViewportSize({ width: 393, height: 850 });
  await page.goto("/zh-HK/videos");
  await expect(page.getByRole("link", { name: "前往登入" })).toBeVisible();
  expect((await page.request.get("/api/videos")).status()).toBe(401);
  await signIn(page);
  await page.goto("/zh-HK/videos");
  await page.getByLabel("你想解釋甚麼？").fill("Out of quota");
  await page.getByLabel("我已獲准分享這些材料作上述處理。").check();
  await page.getByRole("button", { name: "草擬分鏡" }).click();
  await expect(page.getByRole("alert").filter({ hasText: "此操作已達每月用量上限。" })).toBeVisible();
  await page.getByRole("radio", { name: "貼上文字" }).check();
  await page.getByLabel("貼上溫習材料").fill("正弦波會按固定週期重複。");
  await page.getByRole("button", { name: "草擬分鏡" }).click();
  await expect(page.getByRole("heading", { name: "頻率與波形" })).toBeVisible();
  await expect(page.getByLabel("場景 1 旁白")).toHaveValue("正弦波會按固定週期重複。");
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
});

test("keeps the edited storyboard and requires new consent after a narrator change", async ({ page, request }) => {
  await signIn(page);
  await page.goto("/zh-HK/videos");
  await page.getByLabel("旁白語言").selectOption("en");
  await page.getByLabel("你想解釋甚麼？").fill("A study topic");
  await page.getByLabel("我已獲准分享這些材料作上述處理。").check();
  await page.getByRole("button", { name: "草擬分鏡" }).click();
  const narration = page.getByLabel("場景 1 旁白");
  await narration.fill("Processor switch fixture");
  await expect(narration).toHaveAttribute("lang", "en");
  await expect(page.getByText(/ElevenLabs 會接收你審閱後的旁白/)).toBeVisible();
  const consent = page.getByLabel("我同意上述旁白處理方式，並已獲准使用審閱後的文字。");
  const render = page.getByRole("button", { name: "製作短片", exact: true });
  await expect(consent).not.toBeChecked();
  await consent.check();
  const refused = page.waitForResponse((response) => response.url().endsWith("/api/videos") && response.status() === 409);
  await render.click();
  const first = (await refused).request().postDataJSON();
  expect(first.narrationProvider).toBe("elevenlabs");
  await expect(page.getByRole("alert").filter({ hasText: "旁白處理方式已更改" })).toBeVisible();
  await expect(page.getByText(/Kokoro 會在我們設於 Modal 的製作系統內/)).toBeVisible();
  await expect(narration).toHaveValue("Processor switch fixture");
  await expect(consent).not.toBeChecked();
  await expect(render).toBeDisabled();
  expect(await (await request.get(mock + "/study-test/accepted?id=" + first.jobId)).json()).toEqual({});
  await consent.check();
  await render.click();
  await expect(page.getByRole("status").filter({ hasText: "正在合成旁白" })).toBeVisible();
  expect(page.url()).toBe(origin + "/zh-HK/videos/" + first.jobId);
  expect(await (await request.get(mock + "/study-test/accepted?id=" + first.jobId)).json()).toEqual({
    narration: "Processor switch fixture", narrator: "kokoro",
  });
  await request.post(mock + "/study-test/finish", { data: { id: first.jobId } });
});
