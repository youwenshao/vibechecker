import { authClient, privateJson, sameOrigin, viewer } from "../../../../lib/server/auth";
import { readStudyJob, studyBucket, studyRow, studyUnavailable } from "../../../../lib/server/study";
import { jobIdSchema, mediaStorage } from "../../../../lib/server/transcriptions";

type Context = RouteContext<"/api/videos/[id]">;
const missing = () => privateJson({ code: "not_found" }, 404);

export async function GET(req: Request, context: Context) {
  try {
    const { id } = await context.params;
    if (!jobIdSchema.safeParse(id).success) return missing();
    const owner = await viewer();
    if (!owner) return privateJson({ code: "auth_required" }, 401);
    const row = await readStudyJob(owner, id);
    if (!row) return missing();
    const { object_key, ...job } = row;
    if (new URL(req.url).searchParams.get("download") !== "1") return privateJson({ job: studyRow.parse(job) });
    if (job.status !== "complete" || !object_key) return missing();
    const expiry = Math.min(120, Math.floor((Date.parse(job.expires_at) - Date.now()) / 1000));
    if (expiry < 1) return missing();
    const { data, error } = await mediaStorage(studyBucket).createSignedUrl(
      object_key, expiry, { download: "study-video.mp4" },
    );
    if (error || !data?.signedUrl) return studyUnavailable();
    return privateJson({ url: data.signedUrl });
  } catch { return studyUnavailable(); }
}

export async function DELETE(req: Request, context: Context) {
  if (!sameOrigin(req)) return privateJson({ code: "invalid_request" }, 403);
  try {
    const { id } = await context.params;
    if (!jobIdSchema.safeParse(id).success) return missing();
    const owner = await viewer();
    if (!owner) return privateJson({ code: "auth_required" }, 401);
    const job = await readStudyJob(owner, id);
    if (!job) return missing();
    const client = await authClient();
    const { error } = await client.from("study_video_jobs").delete().eq("id", id).eq("owner_id", owner);
    if (error) return studyUnavailable();
    if (job.object_key) {
      try { await mediaStorage(studyBucket).remove([job.object_key]); } catch {}
    }
    return privateJson({ deleted: true });
  } catch { return studyUnavailable(); }
}
