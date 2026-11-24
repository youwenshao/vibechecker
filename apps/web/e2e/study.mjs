import { createHash, createHmac, randomUUID } from "node:crypto";

const secret = "e2e-only-inference-signing-secret-32-bytes";
const prefix = "/v1/study-videos";
const jobs = new Map();
const holds = new Map();
const downloads = new Map();
const hostedCapability = { locales: ["en", "zh-HK"], monthlyDrafts: 3, monthlyRenders: 2, provider: "elevenlabs" };
const kokoroCapability = { locales: ["en"], monthlyDrafts: 3, monthlyRenders: 1, provider: "kokoro" };

export async function handleStudy(req, res, url, bytes, json, input, user) {
  const { pathname, searchParams } = url;
  function reject(code, status) {
    res.statusCode = status;
    json({ code });
    return true;
  }
  if (pathname.startsWith(prefix)) {
    const signature = createHmac("sha256", secret).update([
      req.method, pathname + url.search, req.headers["x-vibe-time"], req.headers["x-vibe-id"],
      createHash("sha256").update(bytes).digest("hex"),
    ].join("\n")).digest("hex");
    if (req.headers["x-vibe-signature"] !== signature) return reject("invalid_request", 403);
    if (pathname === prefix + "/capabilities") {
      json(hostedCapability);
    } else if (pathname === prefix + "/draft") {
      if (input.source.kind === "topic" && input.source.text === "Out of quota") return reject("quota_exceeded", 429);
      const chinese = input.locale === "zh-HK";
      json({ storyboard: {
        version: 1, aspect: "9:16", locale: input.locale,
        title: chinese ? "頻率與波形" : "Frequencies and waves",
        scenes: [{ seconds: 8, narration: input.source.text,
          visual: { type: "functionPlot", xLabel: "Time", yLabel: "Displacement", xExtent: 6, yExtent: 2,
            family: "sine", scale: 1, shift: 0, offset: 0 } }],
      } });
    } else if (pathname === prefix) {
      const { jobId, ownerId, storyboard, narrationProvider } = input;
      const capability = storyboard.scenes[0].narration === "Processor switch fixture" ? kokoroCapability : hostedCapability;
      if (narrationProvider !== capability.provider) {
        res.statusCode = 409;
        json({ code: "narration_provider_changed", capability });
        return true;
      }
      if (!capability.locales.includes(storyboard.locale)) return reject("language_unavailable", 400);
      const previous = jobs.get(jobId);
      if (previous && previous.owner !== ownerId) return reject("job_conflict", 409);
      if (!previous) jobs.set(jobId, {
        owner: ownerId, id: jobId, status: "queued", duration_ms: null, error_code: null,
        created_at: new Date().toISOString(), expires_at: new Date(Date.now() + 30 * 86400000).toISOString(),
        object_key: null, narration: storyboard.scenes[0].narration, narrator: narrationProvider,
      });
      res.statusCode = 202;
      json({ jobId });
    } else {
      const job = jobs.get(pathname.split("/").at(-2));
      if (!job || job.owner !== searchParams.get("owner")) return reject("not_found", 404);
      res.writeHead(200, { "content-type": "application/x-ndjson" });
      if (job.status === "complete") {
        res.end(JSON.stringify({ type: "done", jobId: job.id }) + "\n");
        return true;
      }
      res.write(JSON.stringify({ jobId: job.id, type: "progress", stage: "narrating", percent: 50 }) + "\n");
      await new Promise((resolve) => {
        const timer = setTimeout(resolve, 15_000);
        holds.set(job.id, () => { clearTimeout(timer); resolve(); });
      });
      holds.delete(job.id);
      if (!jobs.has(job.id)) { res.end(); return true; }
      job.object_key = job.owner + "/" + job.id + "/1.mp4";
      job.duration_ms = 8000;
      job.status = "complete";
      res.end(JSON.stringify({ type: "done", jobId: job.id }) + "\n");
    }
  } else if (pathname === "/rest/v1/study_video_jobs") {
    const owner = searchParams.get("owner_id")?.slice(3);
    const id = searchParams.get("id")?.slice(3);
    const rows = [...jobs.values()].filter((job) => job.owner === owner && (!id || job.id === id));
    if (req.method === "DELETE") {
      if (user?.id !== owner) return reject("auth_required", 403);
      for (const row of rows) jobs.delete(row.id);
      json(null);
    } else {
      const keys = searchParams.get("select")?.split(",") ?? [];
      json(rows.map((row) => Object.fromEntries(keys.map((key) => [key, row[key]]))));
    }
  } else if (pathname.startsWith("/storage/v1/object/sign/study-videos/")) {
    if (req.method === "POST") {
      const key = pathname.split("/").slice(-3).join("/");
      if (req.headers.apikey !== "local-test-only" || input.expiresIn > 120 ||
          ![...jobs.values()].some((row) => row.object_key === key)) return reject("not_found", 404);
      const token = randomUUID();
      downloads.set(token, key);
      json({ signedURL: "/object/sign/study-videos/" + key + "?token=" + token });
    } else {
      const key = downloads.get(searchParams.get("token"));
      if (!key || !pathname.endsWith(key) || ![...jobs.values()].some((row) => row.object_key === key)) {
        return reject("not_found", 404);
      }
      res.writeHead(200, {
        "content-type": "video/mp4", "content-disposition": 'attachment; filename="study-video.mp4"',
      });
      res.end(Buffer.from("mock-mp4"));
    }
  } else if (pathname === "/storage/v1/object/study-videos" && req.method === "DELETE") {
    for (const [token, key] of downloads) if (input.prefixes.includes(key)) downloads.delete(token);
    json([]);
  } else if (pathname === "/study-test/finish") {
    holds.get(input.id)?.();
    json(true);
  } else if (pathname === "/study-test/accepted") {
    const job = jobs.get(searchParams.get("id"));
    json({ narration: job?.narration, narrator: job?.narrator });
  } else return false;
  return true;
}
