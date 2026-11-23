import { randomUUID } from "node:crypto";
import { isIP } from "node:net";
import { TranscriptionJobRequest } from "@vibechecker/contracts/transcription";
import { z } from "zod";
import { privateJson, sameOrigin, viewer } from "../../../lib/server/auth";
import { env, readBody, verifyTurnstile } from "../../../lib/server/security";
import { rest } from "../../../lib/server/store";
import {
  collection, lectureCapability, mediaInference, mediaRow, mediaStorage,
  uploadEndpoint, uploadKey, uploadReceipt, validUploadReceipt,
} from "../../../lib/server/transcriptions";
import { reportServiceFailure } from "../../../lib/telemetry";

const form = z.discriminatedUnion("action", [
  z.strictObject({
    action: z.literal("prepare"),
    durationMs: TranscriptionJobRequest.shape.durationMs,
    turnstileToken: z.string().min(1).max(2048),
  }),
  TranscriptionJobRequest.omit({ ownerId: true, objectKey: true }).extend({
    action: z.literal("submit"),
    receipt: z.string().max(100),
  }),
]);
const refusals = z.enum(["audio_missing", "quota_exceeded", "job_conflict", "invalid_request"]);
const pagination = z.tuple([mediaRow.shape.created_at, mediaRow.shape.id]);
const limit = 30;
const unavailable = () => privateJson({ code: "media_unavailable" }, 503);

export async function GET(req: Request) {
  const query = new URL(req.url).searchParams;
  if (query.get("capabilities") === "1") {
    const capability = await lectureCapability(req.signal);
    return privateJson({ capability });
  }
  try {
    const owner = await viewer();
    if (!owner) return privateJson({ code: "auth_required" }, 401);
    const filters = new URLSearchParams({
      select: "id,status,audio_seconds,created_at", owner_id: "eq." + owner,
      order: "created_at.desc,id.desc", limit: String(limit + 1),
    });
    const before = query.get("before");
    if (before) {
      try {
        const [date, id] = pagination.parse(JSON.parse(before));
        filters.set("or", "(created_at.lt." + date + ",and(created_at.eq." + date + ",id.lt." + id + "))");
      } catch { return privateJson({ code: "invalid_request" }, 400); }
    }
    const rows = z.array(mediaRow).max(limit + 1).parse(await rest("media_jobs?" + filters));
    return privateJson({ rows: rows.slice(0, limit), more: rows.length > limit });
  } catch {
    await reportServiceFailure("transcriptions");
    return unavailable();
  }
}

export async function POST(req: Request) {
  if (!sameOrigin(req)) return privateJson({ code: "invalid_request" }, 403);
  let data;
  try {
    data = form.parse(JSON.parse(await readBody(req, 64_000)));
  } catch {
    return privateJson({ code: "invalid_request" }, 400);
  }
  try {
    const owner = await viewer();
    if (!owner) return privateJson({ code: "auth_required" }, 401);
    if (data.action === "prepare") {
      const capability = await lectureCapability(req.signal);
      if (!capability) return unavailable();
      const forwarded = process.env.VERCEL ? req.headers.get("x-vercel-forwarded-for")?.split(",")[0]?.trim() : undefined;
      const ip = forwarded && isIP(forwarded) ? forwarded : "unknown";
      if (!(await verifyTurnstile(data.turnstileToken, ip, "transcriptions"))) {
        return privateJson({ code: "turnstile" }, 403);
      }
      const month = new Date().toISOString().slice(0, 7) + "-01";
      const usage = z.array(z.object({ audio_seconds: z.number().int().nonnegative() })).max(1).parse(await rest(
        "audio_quota_usage?select=audio_seconds&owner_id=eq." + owner + "&usage_month=eq." + month,
      ));
      const remaining = capability.monthlyAudioSeconds - (usage[0]?.audio_seconds ?? 0);
      if (Math.ceil(data.durationMs / 1000) > remaining) return privateJson({ code: "quota_exceeded" }, 429);
      const jobId = randomUUID();
      const objectKey = uploadKey(owner, jobId);
      const { data: signed, error } = await mediaStorage().createSignedUploadUrl(objectKey, { upsert: false });
      if (error || !signed?.token) return unavailable();
      return privateJson({
        jobId, objectKey, token: signed.token, endpoint: uploadEndpoint(), apiKey: env("SUPABASE_PUBLISHABLE_KEY"),
        receipt: uploadReceipt(owner, jobId, data.durationMs),
      });
    }
    const { receipt, action: _action, ...fields } = data;
    if (!validUploadReceipt(receipt, owner, fields.jobId, fields.durationMs)) {
      return privateJson({ code: "upload_ticket_expired" }, 403);
    }
    const payload = TranscriptionJobRequest.parse({
      ...fields, ownerId: owner, objectKey: uploadKey(owner, fields.jobId),
    });
    const response = await mediaInference(collection, AbortSignal.any([req.signal, AbortSignal.timeout(15000)]), JSON.stringify(payload));
    if (response.status === 202) {
      await response.body?.cancel();
      return privateJson({ jobId: fields.jobId }, 202);
    }
    const refusal = refusals.safeParse((await response.json()).code);
    if (refusal.success && [400, 404, 409, 429].includes(response.status)) {
      return privateJson({ code: refusal.data }, response.status);
    }
    return unavailable();
  } catch {
    await reportServiceFailure("transcriptions");
    return unavailable();
  }
}
