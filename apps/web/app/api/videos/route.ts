import { isIP } from "node:net";
import { Storyboard } from "@vibechecker/contracts/storyboard";
import { StudyCapability, StudyDraftRequest, StudyNarrationProvider, StudyRenderRequest } from "@vibechecker/contracts/study-video";
import { Transcript } from "@vibechecker/contracts/transcription";
import { z } from "zod";
import { privateJson, sameOrigin, viewer } from "../../../lib/server/auth";
import { decryptTranscript } from "../../../lib/server/envelope";
import { readBody, verifyTurnstile } from "../../../lib/server/security";
import { rest } from "../../../lib/server/store";
import { readStudyRows, studyCapabilities, studyInference, studyPath, studyRow, studyUnavailable } from "../../../lib/server/study";

export const maxDuration = 90;

const id = StudyRenderRequest.shape.jobId;
const proof = { turnstileToken: z.string().min(1).max(2048), permission: z.literal(true) };
const source = z.discriminatedUnion("kind", [
  z.strictObject({ kind: z.literal("topic"), text: z.string().trim().min(1).max(240) }),
  z.strictObject({ kind: z.literal("text"), text: z.string().trim().min(1).max(36000) }),
  z.strictObject({ kind: z.literal("transcript"), id }),
]);
const input = z.discriminatedUnion("action", [
  z.strictObject({ action: z.literal("draft"), draftId: id, locale: Storyboard.shape.locale, source, ...proof }),
  StudyRenderRequest.omit({ ownerId: true }).extend({
    action: z.literal("render"), narrationProvider: StudyNarrationProvider, ...proof,
  }),
]);
const cursor = z.tuple([studyRow.shape.created_at, id]);
const refusals = z.enum(["quota_exceeded", "language_unavailable", "draft_exists", "draft_failed", "job_conflict", "invalid_request"]);
const changedNarrator = z.strictObject({
  code: z.literal("narration_provider_changed"), capability: StudyCapability,
});

export async function GET(req: Request) {
  const before = new URL(req.url).searchParams.get("before");
  let key: [string, string] | null = null;
  try {
    if (before) key = cursor.parse(JSON.parse(before));
  } catch { return privateJson({ code: "invalid_request" }, 400); }
  try {
    const owner = await viewer();
    if (!owner) return privateJson({ code: "auth_required" }, 401);
    const [rows, capability] = await Promise.all([
      readStudyRows(owner, key),
      before ? null : studyCapabilities(req.signal),
    ]);
    return privateJson({ rows: rows.slice(0, 30), more: rows.length > 30, capability });
  } catch { return studyUnavailable(); }
}

async function transcriptSource(owner: string, lecture: string) {
  const envelope = await rest("rpc/read_media_transcript", { p_job: lecture, p_owner: owner });
  if (!envelope) return null;
  const transcript = Transcript.parse(JSON.parse(decryptTranscript(envelope, lecture, owner)));
  if (transcript.jobId !== lecture) throw Error("Unexpected transcript");
  let text = transcript.summary ?? "";
  for (const paragraph of transcript.paragraphs) {
    const remaining = 36000 - text.length - 2;
    if (remaining <= 0) break;
    text += "\n\n" + paragraph.text.slice(0, remaining).replace(/[\uD800-\uDBFF]$/, "");
  }
  return text.trim();
}

export async function POST(req: Request) {
  if (!sameOrigin(req)) return privateJson({ code: "invalid_request" }, 403);
  let data;
  try { data = input.parse(JSON.parse(await readBody(req, 240_000))); }
  catch { return privateJson({ code: "invalid_request" }, 400); }
  try {
    const ownerId = await viewer();
    if (!ownerId) return privateJson({ code: "auth_required" }, 401);
    const forwarded = process.env.VERCEL ? req.headers.get("x-vercel-forwarded-for")?.split(",")[0]?.trim() : undefined;
    const address = forwarded && isIP(forwarded) ? forwarded : "unknown";
    if (!(await verifyTurnstile(data.turnstileToken, address, "study_videos"))) return privateJson({ code: "turnstile" }, 403);
    let payload;
    if (data.action === "draft") {
      const ref = data.source;
      const text = ref.kind === "transcript" ? await transcriptSource(ownerId, ref.id) : ref.text;
      if (!text) return privateJson({ code: "transcript_unavailable" }, 404);
      payload = StudyDraftRequest.parse({
        ownerId, draftId: data.draftId, locale: data.locale, source: { kind: ref.kind, text },
      });
    } else payload = StudyRenderRequest.parse({
      ownerId, jobId: data.jobId, storyboard: data.storyboard, narrationProvider: data.narrationProvider,
    });
    const draft = data.action === "draft";
    const response = await studyInference(
      draft ? studyPath + "/draft" : studyPath,
      AbortSignal.any([req.signal, AbortSignal.timeout(draft ? 79_000 : 12_000)]), JSON.stringify(payload),
    );
    if (draft && response.ok) {
      const { storyboard } = await response.json();
      return privateJson({ storyboard: Storyboard.parse(storyboard) });
    }
    if (data.action === "render" && response.status === 202) {
      await response.body?.cancel();
      return privateJson({ jobId: data.jobId }, 202);
    }
    const failure = await response.json();
    if (!draft && response.status === 409) {
      const changed = changedNarrator.safeParse(failure);
      if (changed.success) return privateJson(changed.data, 409);
    }
    const parsed = refusals.safeParse(failure.code);
    if (parsed.success && [400, 409, 422, 429].includes(response.status)) {
      return privateJson({ code: parsed.data }, response.status);
    }
    return studyUnavailable();
  } catch { return studyUnavailable(); }
}
