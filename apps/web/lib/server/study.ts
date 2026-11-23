import { StudyFailure } from "@vibechecker/contracts/study-video";
import { z } from "zod";
import { env, signedHeaders } from "./security";
import { jobIdSchema } from "./transcriptions";
import { privateJson } from "./auth";
import { rest } from "./store";
import { reportServiceFailure } from "../telemetry";

export const studyPath = "/v1/study-videos";
export const studyBucket = "study-videos";
const studyColumns = "id,status,created_at,expires_at,duration_ms,error_code";
export const studyRow = z.strictObject({
  id: jobIdSchema,
  status: z.enum(["queued", "processing", "complete", "failed"]),
  created_at: z.iso.datetime({ offset: true }),
  expires_at: z.iso.datetime({ offset: true }),
  duration_ms: z.number().int().min(1).max(90000).nullable(),
  error_code: StudyFailure.nullable(),
});
const studyObject = studyRow.extend({
  object_key: z.string().regex(/^[a-f0-9-]{36}\/[a-f0-9-]{36}\/[1-3]\.mp4$/).nullable(),
});
export type StudyRow = z.infer<typeof studyRow>;
const capabilities = z.strictObject({
  locales: z.array(z.enum(["en", "zh-HK"])).min(1).max(2),
  monthlyDrafts: z.number().int().positive(),
  monthlyRenders: z.number().int().positive(),
  provider: z.literal("elevenlabs"),
});
export type StudyCapability = z.infer<typeof capabilities>;

export function studyInference(path: string, signal: AbortSignal, body = "") {
  const method = body ? "POST" : "GET";
  return fetch(new URL(path, env("STUDY_INFERENCE_URL")), {
    method, signal, cache: "no-store", redirect: "error", body: body || undefined,
    headers: { ...signedHeaders(method, path, body), "content-type": "application/json" },
  });
}

export async function studyCapabilities(signal: AbortSignal) {
  try {
    const response = await studyInference(
      studyPath + "/capabilities", AbortSignal.any([signal, AbortSignal.timeout(8000)]),
    );
    if (response.ok) return capabilities.parse(await response.json());
    await response.body?.cancel();
  } catch {}
  return null;
}

export function readStudyRows(owner: string, cursor: [string, string] | null) {
  const query = new URLSearchParams({
    select: studyColumns, owner_id: "eq." + owner, expires_at: "gt." + new Date().toISOString(),
    order: "created_at.desc,id.desc", limit: "31",
  });
  if (cursor) {
    const [date, id] = cursor;
    query.set("or", "(created_at.lt." + date + ",and(created_at.eq." + date + ",id.lt." + id + "))");
  }
  return rest("study_video_jobs?" + query).then((rows) => z.array(studyRow).max(31).parse(rows));
}

export async function readStudyJob(owner: string, id: string) {
  const query = new URLSearchParams({
    select: studyColumns + ",object_key", owner_id: "eq." + owner, id: "eq." + id,
    expires_at: "gt." + new Date().toISOString(), limit: "1",
  });
  const [row] = z.array(studyObject).max(1).parse(await rest("study_video_jobs?" + query));
  if (row?.object_key && !row.object_key.startsWith(owner + "/" + id + "/")) throw Error("Invalid video path");
  return row;
}

export async function studyUnavailable() {
  await reportServiceFailure("study-videos");
  return privateJson({ code: "video_unavailable" }, 503);
}
