import { StudyVideoEvent } from "@vibechecker/contracts/study-video";
import { readNdjson } from "../../../../../lib/ndjson";
import { privateJson, viewer } from "../../../../../lib/server/auth";
import { studyInference, studyPath, studyUnavailable } from "../../../../../lib/server/study";
import { jobIdSchema } from "../../../../../lib/server/transcriptions";

export const maxDuration = 45;

export async function GET(req: Request, context: RouteContext<"/api/videos/[id]/events">) {
  try {
    const { id } = await context.params;
    if (!jobIdSchema.safeParse(id).success) return privateJson({ code: "not_found" }, 404);
    const owner = await viewer();
    if (!owner) return privateJson({ code: "auth_required" }, 401);
    const response = await studyInference(
      studyPath + "/" + id + "/events?owner=" + owner, AbortSignal.any([req.signal, AbortSignal.timeout(35000)]),
    );
    if (response.status === 404) {
      await response.body?.cancel();
      return privateJson({ code: "not_found" }, 404);
    }
    if (!response.ok || !response.body || !response.headers.get("content-type")?.includes("application/x-ndjson")) {
      await response.body?.cancel();
      return studyUnavailable();
    }
    const events = readNdjson(response.body, StudyVideoEvent.parse, 1024);
    const encoder = new TextEncoder();
    return new Response(new ReadableStream<Uint8Array>({
      async pull(controller) {
        try {
          const event = await events.next();
          if (event.done) controller.close();
          else if (event.value.jobId === id) controller.enqueue(encoder.encode(JSON.stringify(event.value) + "\n"));
          else throw Error("Unexpected job");
        } catch {
          await events.return(undefined).catch(() => {});
          controller.close();
        }
      },
      async cancel() { await events.return(undefined).catch(() => {}); },
    }), { headers: { "content-type": "application/x-ndjson", "cache-control": "private, no-store", "x-accel-buffering": "no" } });
  } catch { return studyUnavailable(); }
}
