import { TranscriptionEvent, type TranscriptionJobRequest } from "@vibechecker/contracts/transcription";
import { readNdjson } from "../ndjson";

export const lectureApi = "/api/transcriptions";
export type Processor = "scribe-v3" | "assemblyai-stt-3.7" | "nova-3" | "whisper-large-v3";
export type Capability = { monthlyAudioSeconds: number; primary: Processor; fallback: Processor };
export type LectureOptions = TranscriptionJobRequest["options"];
export type UploadTicket = { jobId: string; objectKey: string; token: string; endpoint: string; apiKey: string; receipt: string };
export type UploadSession = { ticket: UploadTicket; url?: string; uploaded?: boolean };

export class LectureRequestError extends Error {
  constructor(readonly code: string, readonly status: number) {
    super("Lecture request failed");
  }
}

export async function lectureRequest<T>(path = "", init?: RequestInit): Promise<T> {
  const response = await fetch(lectureApi + path, { ...init, cache: "no-store" });
  if (response.ok) return response.json();
  const result = await response.json().catch(() => ({}));
  throw new LectureRequestError(typeof result.code === "string" ? result.code : "", response.status);
}

export function lectureMutation<T>(method: "POST" | "PATCH" | "DELETE", path = "", data?: unknown, signal?: AbortSignal) {
  return lectureRequest<T>(path, {
    method, signal, headers: { "content-type": "application/json" }, body: JSON.stringify(data ?? {}),
  });
}

export async function uploadLecture(blob: Blob, session: UploadSession, signal: AbortSignal, progress: (part: number) => void) {
  const { Upload } = await import("tus-js-client");
  signal.throwIfAborted();
  await new Promise<void>((resolve, reject) => {
    const ticket = session.ticket;
    const upload = new Upload(blob, {
      endpoint: ticket.endpoint,
      uploadUrl: session.url,
      headers: { "x-signature": ticket.token, apikey: ticket.apiKey },
      metadata: {
        bucketName: "lecture-audio", objectName: ticket.objectKey, contentType: "audio/ogg", cacheControl: "0",
      },
      onUploadUrlAvailable() { session.url = upload.url ?? undefined; },
      chunkSize: 6 * 1024 * 1024,
      retryDelays: [0, 1000, 3000, 5000],
      storeFingerprintForResuming: false,
      onProgress: (bytes, total) => progress(bytes / total),
      onError(error) { finish(); reject(error); },
      onSuccess() { finish(); resolve(); },
    });
    const cancel = () => {
      finish();
      void upload.abort().catch(() => {});
      reject(signal.reason);
    };
    const finish = () => signal.removeEventListener("abort", cancel);
    signal.addEventListener("abort", cancel, { once: true });
    upload.start();
  });
}

export async function* lectureEvents(jobId: string, signal: AbortSignal) {
  const response = await fetch(lectureApi + "/" + jobId + "/events", { cache: "no-store", signal });
  if (!response.ok || !response.body) throw new LectureRequestError("", response.status);
  yield* readNdjson(response.body, TranscriptionEvent.parse, 1024);
}
