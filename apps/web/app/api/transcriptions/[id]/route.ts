import { Transcript } from "@vibechecker/contracts/transcription";
import { z } from "zod";
import { authClient, privateJson, sameOrigin, viewer } from "../../../../lib/server/auth";
import { decryptTranscript } from "../../../../lib/server/envelope";
import { rest } from "../../../../lib/server/store";
import { jobIdSchema, mediaRow, mediaStorage, uploadKey } from "../../../../lib/server/transcriptions";
import { reportServiceFailure } from "../../../../lib/telemetry";

type Context = RouteContext<"/api/transcriptions/[id]">;
const missing = () => privateJson({ code: "not_found" }, 404);

async function withJob(context: Context, action: (id: string, owner: string) => Promise<Response>) {
  try {
    const { id } = await context.params;
    if (!jobIdSchema.safeParse(id).success) return missing();
    const owner = await viewer();
    return owner ? await action(id, owner) : privateJson({ code: "auth_required" }, 401);
  } catch {
    await reportServiceFailure("transcriptions");
    return privateJson({ code: "media_unavailable" }, 503);
  }
}

export function GET(_req: Request, context: Context) {
  return withJob(context, async (id, owner) => {
    const [job] = z.array(mediaRow).max(1).parse(await rest(
      "media_jobs?select=id,status,audio_seconds,created_at&id=eq." + id + "&owner_id=eq." + owner,
    ));
    if (!job) return missing();
    if (job.status !== "complete") return privateJson({ job, transcript: null });
    const envelope = await rest("rpc/read_media_transcript", { p_job: id, p_owner: owner });
    if (!envelope) return privateJson({ job, transcript: null });
    const transcript = Transcript.parse(JSON.parse(decryptTranscript(envelope, id, owner)));
    if (transcript.jobId !== id) throw Error("Unexpected job");
    return privateJson({ job, transcript });
  });
}

export function PATCH(req: Request, context: Context) {
  if (!sameOrigin(req)) return privateJson({ code: "invalid_request" }, 403);
  return withJob(context, async (id, owner) => {
    const expires = await rest("rpc/renew_media_transcript", { p_job: id, p_owner: owner });
    return expires ? privateJson({ expires: z.iso.datetime({ offset: true }).parse(expires) }) : missing();
  });
}

export function DELETE(req: Request, context: Context) {
  if (!sameOrigin(req)) return privateJson({ code: "invalid_request" }, 403);
  return withJob(context, async (id, owner) => {
    const client = await authClient();
    const { error } = await client.from("media_jobs").delete().eq("id", id).eq("owner_id", owner);
    if (error) throw Error("Deletion failed");
    // The job is gone. Cron also removes abandoned uploads if Storage is unreachable.
    try { await mediaStorage().remove([uploadKey(owner, id)]); } catch {}
    return privateJson({ deleted: true });
  });
}
