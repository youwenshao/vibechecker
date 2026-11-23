import { createCipheriv, createHash, createHmac, randomBytes, randomUUID } from "node:crypto";

const inferenceSecret = "e2e-only-inference-signing-secret-32-bytes";
const pendingUploads = new Map(), stored = new Map(), jobs = new Map();

export function seedStudyLecture(owner) {
  const id = randomUUID();
  const paragraphs = [{ startMs: 0, endMs: 10000, text: "Fourier transforms describe frequencies." }];
  jobs.set(id, {
    owner, id, created_at: new Date().toISOString(), status: "complete", audio_seconds: 10,
    envelope: transcriptEnvelope({ jobId: id, language: "en", durationMs: 10000, segments: [], paragraphs }, owner, id),
  });
  return id;
}

function transcriptEnvelope(value, owner, id) {
  const context = "transcript/" + owner + "/" + id;
  const key = randomBytes(32);
  function seal(data, secret, aad) {
    const nonce = randomBytes(12);
    const cipher = createCipheriv("aes-256-gcm", secret, nonce);
    cipher.setAAD(Buffer.from(aad));
    const encrypted = Buffer.concat([cipher.update(data), cipher.final()]);
    return Buffer.concat([nonce, cipher.getAuthTag(), encrypted]).toString("base64");
  }
  return {
    v: 1, wrapped: seal(key, Buffer.alloc(32, 8), "key/" + context),
    ciphertext: seal(Buffer.from(JSON.stringify(value)), key, context),
  };
}

export async function handleMedia(req, res, url, bytes, json, input, user) {
  const { pathname, searchParams } = url;
  const signedRoute = pathname.startsWith("/v1/transcriptions");
  if (signedRoute) {
    const signature = createHmac("sha256", inferenceSecret).update([
      req.method, pathname + url.search, req.headers["x-vibe-time"], req.headers["x-vibe-id"],
      createHash("sha256").update(bytes).digest("hex"),
    ].join("\n")).digest("hex");
    if (req.headers["x-vibe-signature"] !== signature) {
      res.statusCode = 403; json({}); return true;
    }
  }
  if (pathname === "/v1/transcriptions/capabilities") {
    json({ primary: "scribe-v3", fallback: "assemblyai-stt-3.7", monthlyAudioSeconds: 1800 });
  } else if (pathname === "/rest/v1/audio_quota_usage") {
    json([]);
  } else if (pathname.startsWith("/storage/v1/object/upload/sign/lecture-audio/")) {
    if (req.headers.apikey !== "local-test-only" || req.headers["x-upsert"] === "true") {
      res.statusCode = 403; json({}); return true;
    }
    const objectKey = pathname.split("/").slice(-2).join("/");
    const token = randomUUID();
    stored.set(objectKey, { token, uploaded: false });
    json({ url: "/object/upload/sign/lecture-audio/" + objectKey + "?token=" + token });
  } else if (pathname.startsWith("/storage/v1/upload/resumable/sign")) {
    res.setHeader("access-control-allow-origin", "http://127.0.0.1:4327");
    res.setHeader("access-control-allow-methods", "POST, PATCH, HEAD, OPTIONS");
    res.setHeader("access-control-allow-headers", "*");
    res.setHeader("access-control-expose-headers", "Location, Upload-Offset, Upload-Length, Tus-Resumable");
    res.setHeader("tus-resumable", "1.0.0");
    if (req.method === "OPTIONS") { res.writeHead(204).end(); return true; }
    if (req.headers.apikey !== "local-publishable-test-key") { res.writeHead(403).end(); return true; }
    const token = req.headers["x-signature"];
    if (req.method === "POST") {
      const metadata = Object.fromEntries(String(req.headers["upload-metadata"]).split(",").map((entry) => {
        const [name, value] = entry.split(" ");
        return [name, Buffer.from(value, "base64").toString()];
      }));
      const object = stored.get(metadata.objectName);
      if (object?.token !== token || metadata.bucketName !== "lecture-audio" || metadata.contentType !== "audio/ogg") {
        res.writeHead(403).end(); return true;
      }
      const id = randomUUID();
      pendingUploads.set(id, { object, offset: 0, length: Number(req.headers["upload-length"]), needsRetry: true });
      res.writeHead(201, { location: pathname + "/" + id }).end();
      return true;
    }
    const upload = pendingUploads.get(pathname.split("/").at(-1));
    if (!upload || upload.object.token !== token) { res.writeHead(403).end(); return true; }
    if (req.method === "HEAD") {
      upload.object.resumed = upload.offset > 0;
      res.writeHead(200, { "upload-offset": upload.offset, "upload-length": upload.length }).end();
      return true;
    }
    if (req.method !== "PATCH" || Number(req.headers["upload-offset"]) !== upload.offset) {
      res.writeHead(409).end(); return true;
    }
    if (upload.needsRetry) {
      if (bytes.subarray(0, 4).toString() !== "OggS" || !bytes.includes(Buffer.from("OpusHead"))) {
        res.writeHead(422).end(); return true;
      }
      upload.needsRetry = false;
      upload.offset += Math.floor(bytes.length / 2);
      res.writeHead(503).end();
      return true;
    }
    upload.offset += bytes.length;
    upload.object.uploaded = upload.offset === upload.length;
    res.writeHead(204, { "upload-offset": upload.offset }).end();
  } else if (pathname === "/storage/v1/object/lecture-audio" && req.method === "DELETE") {
    for (const key of input.prefixes ?? []) stored.delete(key);
    json([]);
  } else if (pathname === "/v1/transcriptions") {
    const object = stored.get(input.objectKey);
    if (input.objectKey !== input.ownerId + "/" + input.jobId + ".opus" || !object?.uploaded || !object?.resumed) {
      res.statusCode = 404; json({ code: "audio_missing" }); return true;
    }
    const paragraph = { startMs: 0, endMs: input.durationMs, text: "Quantum entanglement connects the measurements." };
    const transcript = {
      jobId: input.jobId, language: "en", durationMs: input.durationMs, segments: [], paragraphs: [paragraph],
      ...(input.options.summaryAndNotes ? { summary: "A lecture on entanglement.", notes: ["Compare the two measurements."] } : {}),
      ...(input.options.translateZhHK ? { zhHK: [{ ...paragraph, text: "量子糾纏把兩項測量連繫起來。" }] } : {}),
    };
    const job = {
      owner: input.ownerId, created_at: new Date().toISOString(), id: input.jobId, status: "queued",
      audio_seconds: Math.ceil(input.durationMs / 1000), glossary: input.glossary,
      envelope: transcriptEnvelope(transcript, input.ownerId, input.jobId),
    };
    jobs.set(input.jobId, job);
    res.statusCode = 202; json({ jobId: input.jobId });
  } else if (signedRoute) {
    const job = jobs.get(pathname.split("/").at(-2));
    if (!job || searchParams.get("owner") !== job.owner) { res.statusCode = 404; json({}); return true; }
    res.writeHead(200, { "content-type": "application/x-ndjson" });
    res.write(JSON.stringify({ jobId: job.id, type: "progress", stage: "transcribing", percent: 40 }) + "\n");
    await new Promise((resolve) => setTimeout(resolve, 150));
    job.status = "complete";
    res.end(JSON.stringify({ jobId: job.id, type: "done" }) + "\n");
  } else if (pathname === "/rest/v1/media_jobs") {
    const owner = searchParams.get("owner_id")?.slice(3);
    const id = searchParams.get("id")?.slice(3);
    const rows = [...jobs.values()].filter((row) => row.owner === owner && (!id || row.id === id)).reverse();
    if (req.method === "DELETE") {
      if (user?.id !== owner) { res.statusCode = 403; json({}); return true; }
      for (const row of rows) jobs.delete(row.id);
      json(null);
    } else json(rows.map(({ id, status, audio_seconds, created_at }) => ({ id, status, audio_seconds, created_at })));
  } else if (pathname === "/rest/v1/rpc/read_media_transcript" || pathname === "/rest/v1/rpc/renew_media_transcript") {
    const job = jobs.get(input.p_job);
    json(job?.owner === input.p_owner
      ? pathname.includes("renew") ? new Date(Date.now() + 180 * 86400000).toISOString() : job.envelope
      : null);
  } else if (pathname === "/media-test") {
    const job = jobs.get(searchParams.get("id"));
    json(job ? { glossary: job.glossary, uploaded: stored.get(job.owner + "/" + job.id + ".opus")?.uploaded } : null);
  } else return false;
  return true;
}
