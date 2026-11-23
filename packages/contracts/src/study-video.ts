import { z } from "zod";
import { Storyboard } from "@vibechecker/contracts/storyboard";
import { TranscriptionJobRequest } from "@vibechecker/contracts/transcription";

const id = TranscriptionJobRequest.shape.jobId;

export const StudyDraftRequest = z.strictObject({
  ownerId: id,
  draftId: id,
  locale: Storyboard.shape.locale,
  source: z.discriminatedUnion("kind", [
    z.strictObject({ kind: z.literal("topic"), text: z.string().min(1).max(240).regex(/\S/) }),
    z.strictObject({ kind: z.literal("text"), text: z.string().min(1).max(36000).regex(/\S/) }),
    z.strictObject({ kind: z.literal("transcript"), text: z.string().min(1).max(36000).regex(/\S/) }),
  ]),
});
export type StudyDraftRequest = z.infer<typeof StudyDraftRequest>;

export const StudyRenderRequest = z.strictObject({
  ownerId: id,
  jobId: id,
  storyboard: Storyboard,
});
export type StudyRenderRequest = z.infer<typeof StudyRenderRequest>;

export const StudyFailure = z.enum([
  "narration_unavailable", "caption_timing_unavailable", "narration_too_long",
  "animation_failed", "composition_failed", "signing_failed", "render_failed",
]);
const stage = z.enum(["narrating", "animating", "composing", "signing", "saving"]);

export const StudyVideoEvent = z.discriminatedUnion("type", [
  z.strictObject({ type: z.literal("queued"), jobId: id }),
  z.strictObject({ type: z.literal("stage"), jobId: id, stage }),
  z.strictObject({ type: z.literal("progress"), jobId: id, stage, percent: z.number().int().min(0).max(100) }),
  z.strictObject({ type: z.literal("done"), jobId: id }),
  z.strictObject({ type: z.literal("error"), jobId: id, code: StudyFailure }),
]);
export type StudyVideoEvent = z.infer<typeof StudyVideoEvent>;
