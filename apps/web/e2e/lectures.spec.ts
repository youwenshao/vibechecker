import { expect, test, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { readFile } from "node:fs/promises";
import { strToU8, unzipSync, zipSync } from "fflate";

const origin = "http://127.0.0.1:4327";
const mock = "http://127.0.0.1:4328";
const recording = { name: "synthetic.wav", mimeType: "audio/wav", buffer: wav() };

function wav() {
  const rate = 16000;
  const data = Buffer.alloc(44 + rate * 2);
  data.write("RIFF");
  data.writeUInt32LE(data.length - 8, 4);
  data.write("WAVEfmt ", 8);
  data.writeUInt32LE(16, 16);
  data.writeUInt16LE(1, 20);
  data.writeUInt16LE(1, 22);
  data.writeUInt32LE(rate, 24);
  data.writeUInt32LE(rate * 2, 28);
  data.writeUInt16LE(2, 32);
  data.writeUInt16LE(16, 34);
  data.write("data", 36);
  data.writeUInt32LE(rate * 2, 40);
  for (let i = 0; i < rate; i++) data.writeInt16LE(Math.round(Math.sin(i * 0.13) * 1800), 44 + 2 * i);
  return data;
}

async function signIn(page: Page) {
  await page.goto("/en/history");
  await page.getByRole("button", { name: /Google/ }).click();
  await expect(page.getByRole("button", { name: "Sign out" })).toBeVisible();
  await page.goto("/en/lectures");
}

async function mockTurnstile(page: Page) {
  await page.route("https://challenges.cloudflare.com/turnstile/v0/api.js**", (route) =>
    route.fulfill({ contentType: "application/javascript",
      body: "window.turnstile={render(el,o){o.callback(o.action==='auth_check'?'auth-test-token':'lecture-test-token');return 'widget'},remove(){}}",
    }),
  );
}

test("encodes, resumes a signed private upload, reads and exports a lecture", async ({ page, browser, request }, info) => {
  test.setTimeout(90_000);
  await mockTurnstile(page);
  const consoleErrors: string[] = [];
  page.on("pageerror", (error) => consoleErrors.push(error.message));
  let usesWasm = false;
  page.on("request", (request) => { if (request.url().endsWith("ffmpeg-core.wasm")) usesWasm = true; });
  await signIn(page);
  expect(await page.evaluate(() => typeof AudioEncoder)).toBe("function");
  await page.getByLabel("Lecture recording").setInputFiles(recording);
  await expect(page.getByText(/Ready to upload/)).toBeVisible();
  await page.getByText("Course glossary", { exact: true }).click();
  const slide = '<a:t xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">Entanglement entanglement</a:t>';
  await page.getByLabel("Import terms from a file").setInputFiles({
    name: "slides.pptx", mimeType: "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    buffer: Buffer.from(zipSync({ "ppt/slides/slide1.xml": strToU8(slide) })),
  });
  await expect(page.getByLabel(/Terms, one per line/)).toHaveValue("Entanglement");
  await page.getByLabel("Traditional Chinese (Hong Kong)").check();
  await page.getByLabel(/I have permission/).check();
  await page.getByRole("button", { name: "Create transcript" }).click();
  const transcript = page.getByText("Quantum entanglement connects the measurements.");
  await expect(transcript).toBeVisible();
  expect(usesWasm).toBe(false);
  const id = page.url().split("/").at(-1);
  const record = await (await request.get(mock + "/media-test?id=" + id)).json();
  expect(record).toEqual({ glossary: ["Entanglement"], uploaded: true });
  await page.getByRole("searchbox").fill("unknown");
  await expect(page.getByText("No matching passages")).toBeVisible();
  await page.getByRole("searchbox").clear();
  await page.getByRole("button", { name: "Study notes" }).click();
  await expect(page.getByText("Compare the two measurements.")).toBeVisible();
  await page.getByRole("button", { name: "Traditional Chinese", exact: true }).click();
  await expect(page.getByText("量子糾纏把兩項測量連繫起來。")).toBeVisible();
  expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);

  for (const choice of ["pdf", "docx", "md", "zh-srt"]) {
    await page.getByLabel("File format").selectOption(choice);
    const ready = page.waitForEvent("download");
    await page.getByRole("button", { name: "Export", exact: true }).click();
    const download = await ready;
    const file = info.outputPath("lecture-" + download.suggestedFilename());
    await download.saveAs(file);
    const bytes = await readFile(file);
    if (choice === "pdf") {
      expect(bytes.subarray(0, 4).toString()).toBe("%PDF");
      expect(bytes.length).toBeGreaterThan(8000);
    } else if (choice === "docx") {
      const xml = Buffer.from(unzipSync(bytes)["word/document.xml"]).toString();
      expect(xml).toContain("量子糾纏");
      expect(xml).toContain("Compare the two measurements.");
    } else if (choice === "md") {
      expect(bytes.toString()).toContain("## Summary\n\nA lecture on entanglement.");
    } else {
      expect(bytes.toString()).toMatch(/1\n00:00:00,000 --> 00:00:01,\d{3}\n量子糾纏/);
    }
  }

  await page.getByRole("button", { name: "Renew for 180 days" }).click();
  await expect(page.getByText(/Transcript renewed until/)).toBeVisible();
  const outsider = await browser.newPage();
  await mockTurnstile(outsider);
  await signIn(outsider);
  expect((await outsider.request.get(origin + "/api/transcriptions/" + id)).status()).toBe(404);
  expect((await outsider.request.get(origin + "/api/transcriptions/" + id + "/events")).status()).toBe(404);
  await outsider.close();

  await page.getByRole("link", { name: "繁體中文" }).click();
  await expect(page.getByRole("heading", { name: "逐字稿" })).toBeVisible();
  await page.getByRole("button", { name: "刪除講座" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "刪除講座" }).click();
  await expect(page.getByRole("heading", { name: "你的講座庫" })).toBeVisible();
  expect((await page.request.get("/api/transcriptions/" + id)).status()).toBe(404);
  expect(consoleErrors).toEqual([]);
});

test("checks sign-in, quota and the ffmpeg.wasm fallback", async ({ page }) => {
  test.setTimeout(60_000);
  await mockTurnstile(page);
  await page.addInitScript(() => { Object.defineProperty(window, "AudioEncoder", { value: undefined }); });
  await page.goto("/en/lectures");
  await expect(page.getByRole("link", { name: "Go to sign-in" })).toBeVisible();
  const prepare = { action: "prepare", durationMs: 1000, turnstileToken: "lecture-test-token" };
  const post = (data: unknown) => page.request.post("/api/transcriptions", { headers: { origin }, data });
  expect((await post(prepare)).status()).toBe(401);
  await signIn(page);
  expect((await post({ ...prepare, durationMs: 1800001 })).status()).toBe(429);
  expect((await post({ ...prepare, turnstileToken: "browser-test-token" })).status()).toBe(403);
  const loadingWasm = page.waitForResponse((response) => response.url().endsWith("/media-assets/ffmpeg-core.wasm"));
  await page.getByLabel("Lecture recording").setInputFiles(recording);
  expect((await loadingWasm).ok()).toBe(true);
  await expect(page.getByText(/Ready to upload/)).toBeVisible({ timeout: 25_000 });
  await page.getByLabel(/I have permission/).check();
  await page.getByRole("button", { name: "Create transcript" }).click();
  await expect(page.getByText("Quantum entanglement connects the measurements.")).toBeVisible();
  await page.goto("/en/privacy");
  await expect(page.getByText(/configured for uploads are ElevenLabs Scribe v3 and AssemblyAI/)).toBeVisible();
  await expect(page.getByText(/DeepSeek stores data in mainland China/)).toBeVisible();
});
