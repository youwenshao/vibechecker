import { StudyVideoEvent } from "@vibechecker/contracts/study-video";
import { readNdjson } from "../ndjson";

const root = "/api/videos";

export class StudyRequestError extends Error {
  constructor(readonly code: string, readonly status: number) { super("Video request failed"); }
}

export async function studyRequest<T>(path = "", init?: RequestInit): Promise<T> {
  const response = await fetch(root + path, { ...init, cache: "no-store" });
  if (response.ok) return response.json();
  const failure = await response.json().catch(() => ({}));
  throw new StudyRequestError(typeof failure.code === "string" ? failure.code : "", response.status);
}

export function studyMutation<T>(method: "POST" | "DELETE", path: string, payload?: unknown, signal?: AbortSignal) {
  return studyRequest<T>(path, {
    method, signal, headers: { "content-type": "application/json" }, body: JSON.stringify(payload ?? {}),
  });
}

export async function* watchVideo(id: string, signal: AbortSignal) {
  const response = await fetch(root + "/" + id + "/events", { signal, cache: "no-store" });
  if (!response.ok || !response.body) throw new StudyRequestError("", response.status);
  yield* readNdjson(response.body, StudyVideoEvent.parse, 1024);
}
