import { z } from "zod";

const durationLimitMs = 3 * 60 * 60 * 1_000;
const uuidPathSegment = "[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}";
const objectKey = new RegExp("^" + uuidPathSegment + "/" + uuidPathSegment + "\\.opus$");
const milliseconds = z.number().int().min(0).max(durationLimitMs);
const term = z.string().min(1).max(120);
const jobId = z.string().length(36).regex(new RegExp("^" + uuidPathSegment + "$"));

export const TranscriptionJobRequest = z.strictObject({
  jobId,
  ownerId: jobId,
  objectKey: z.string().length(78).regex(objectKey),
  durationMs: milliseconds.min(1),
  glossary: z.array(term).max(100),
  options: z.strictObject({
    summaryAndNotes: z.boolean(),
    translateZhHK: z.boolean(),
  }),
});
export type TranscriptionJobRequest = z.infer<typeof TranscriptionJobRequest>;

const stage = z.enum(["transcribing", "cleaning", "summarizing", "translating", "saving"]);

export const TranscriptionEvent = z.discriminatedUnion("type", [
  z.strictObject({ type: z.literal("queued"), jobId }),
  z.strictObject({ type: z.literal("stage"), jobId, stage }),
  z.strictObject({ type: z.literal("progress"), jobId, stage, percent: z.number().int().min(0).max(100) }),
  z.strictObject({ type: z.literal("done"), jobId }),
  z.strictObject({
    type: z.literal("error"),
    jobId,
    code: z.enum(["audio_expired", "audio_invalid", "provider_unavailable", "processing_failed"]),
  }),
]);
export type TranscriptionEvent = z.infer<typeof TranscriptionEvent>;

const timed = { startMs: milliseconds, endMs: milliseconds.min(1) };
const paragraph = z.strictObject({ ...timed, text: z.string().min(1).max(12_000) });

export const Transcript = z.strictObject({
  jobId,
  language: z.literal("en"),
  durationMs: milliseconds.min(1),
  segments: z.array(z.strictObject({
    ...timed,
    text: z.string().min(1).max(12_000),
    words: z.array(z.strictObject({ ...timed, text: z.string().min(1).max(256) })).max(500),
  })).max(6_000),
  paragraphs: z.array(paragraph).max(6_000),
  summary: z.string().min(1).max(12_000).optional(),
  notes: z.array(z.string().min(1).max(2_000)).max(100).optional(),
  zhHK: z.array(paragraph).max(6_000).optional(),
});
export type Transcript = z.infer<typeof Transcript>;
