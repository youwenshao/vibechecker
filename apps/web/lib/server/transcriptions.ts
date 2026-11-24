import { createClient } from "@supabase/supabase-js";
import { TranscriptionJobRequest } from "@vibechecker/contracts/transcription";
import { z } from "zod";
import { digest, env, equal, signedHeaders } from "./security";

export const collection = "/v1/transcriptions";
export const bucket = "lecture-audio";
export const jobIdSchema = TranscriptionJobRequest.shape.jobId;
export const mediaRow = z.object({
  id: jobIdSchema,
  status: z.enum(["queued", "processing", "complete", "failed"]),
  audio_seconds: z.number().int().min(1).max(10800),
  created_at: z.iso.datetime({ offset: true }),
});
export type MediaRow = z.infer<typeof mediaRow>;

const processor = z.enum(["scribe-v3", "assemblyai-stt-3.7", "nova-3", "whisper-large-v3"]);
const capability = z.strictObject({
  monthlyAudioSeconds: z.number().int().min(1).max(2 ** 31 - 1),
  primary: processor,
  fallback: processor,
}).refine(({ primary, fallback }) => primary !== fallback);

export function mediaInference(path: string, signal: AbortSignal, body = "") {
  const method = body ? "POST" : "GET";
  return fetch(new URL(path, env("FALLBACK_INFERENCE_URL")), {
    method,
    headers: { ...signedHeaders(method, path, body), "content-type": "application/json" },
    body: body || undefined,
    signal,
    cache: "no-store",
    redirect: "error",
  });
}

export async function lectureCapability(signal?: AbortSignal) {
  const timeout = AbortSignal.timeout(5000);
  try {
    const response = await mediaInference(
      collection + "/capabilities", signal ? AbortSignal.any([signal, timeout]) : timeout,
    );
    if (response.ok) return capability.parse(await response.json());
    await response.body?.cancel();
  } catch {
    // The UI can still read previous jobs while admission is unavailable.
  }
  return null;
}

export function mediaStorage(bucketName = bucket) {
  return createClient(env("SUPABASE_URL"), env("SUPABASE_SERVICE_ROLE_KEY"), {
    auth: { persistSession: false, autoRefreshToken: false, detectSessionInUrl: false },
    global: {
      fetch: (input, init) => fetch(input, {
        ...init, cache: "no-store", redirect: "error", signal: AbortSignal.timeout(8000),
      }),
    },
  }).storage.from(bucketName);
}

export function uploadEndpoint() {
  const endpoint = new URL("/storage/v1/upload/resumable/sign", env("SUPABASE_URL"));
  const project = /^([a-z0-9]+)\.supabase\.co$/.exec(endpoint.hostname);
  if (project) endpoint.hostname = project[1] + ".storage.supabase.co";
  return endpoint.toString();
}

export function uploadKey(owner: string, id: string) {
  return owner + "/" + id + ".opus";
}

export function uploadReceipt(owner: string, id: string, durationMs: number) {
  const expires = String(Math.floor(Date.now() / 1000) + 2 * 60 * 60);
  return expires + "." + digest("lecture-upload", owner, id, String(durationMs), expires);
}

export function validUploadReceipt(receipt: string, owner: string, id: string, durationMs: number) {
  const [expires, signature, extra] = receipt.split(".");
  return extra === undefined && /^\d{10}$/.test(expires ?? "") && Number(expires) >= Date.now() / 1000 &&
    equal(signature ?? "", digest("lecture-upload", owner, id, String(durationMs), expires!));
}
