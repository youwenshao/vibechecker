import type { Conversation, TurnEvent } from "../../../lib/agent/types.ts";
import { turnRequest } from "../../../lib/planner-contract.ts";
import { signedInViewer } from "../../../lib/server/auth.ts";
import { input, privateHeaders, reply, sameOrigin } from "../../../lib/server/http.ts";
import { plannerDatabase } from "../../../lib/server/provider.ts";
import { workspaceData } from "../../../lib/server/workspace.ts";

const encoder = new TextEncoder();

export async function POST(request: Request) {
  try {
    if (!sameOrigin(request)) return reply({ error: "forbidden" }, 403);
    const form = await input(request, turnRequest);
    if (!form) return reply({ error: "invalid_input" }, 400);
    const viewer = await signedInViewer();
    if (!viewer) return reply({ error: "sign_in_required" }, 401);
    const { conversationId, locale, ...turn } = form;
    const data = workspaceData(plannerDatabase());
    if (!(await data.owns(viewer.id, conversationId))) return reply({ error: "forbidden" }, 404);
    const recent = await data.history(viewer.id, conversationId, 3);
    const history: NonNullable<Conversation["history"]> = recent.turns.flatMap(
      ({ user, reply }) => [
        { role: "user" as const, content: user.slice(0, 1500) },
        ...(reply ? [{ role: "assistant" as const, content: reply.text.slice(0, 1500) }] : []),
      ],
    );
    const cancelled = new AbortController();
    const iterator = data
      .agent(viewer)
      .runTurn({ id: conversationId, request, history, locale }, turn, cancelled.signal)
      [Symbol.asyncIterator]();
    let next = await iterator.next();
    if (next.done) return reply({ error: "unavailable" }, 503);
    if (next.value.type === "rejected") {
      await iterator.return?.();
      return reply({ error: next.value.reason }, next.value.httpStatus);
    }
    let readFirst = false;
    const stream = new ReadableStream<Uint8Array>({
      async pull(controller) {
        try {
          if (readFirst) next = await iterator.next();
          readFirst = true;
          if (next.done) {
            controller.close();
            return;
          }
          const event: TurnEvent = next.value;
          controller.enqueue(encoder.encode(`${JSON.stringify(event)}\n`));
        } catch {
          const error: TurnEvent = { type: "rejected", reason: "unavailable", httpStatus: 503 };
          try {
            controller.enqueue(encoder.encode(`${JSON.stringify(error)}\n`));
            controller.close();
          } catch {
            /* The caller already disconnected. */
          }
          cancelled.abort();
          await iterator.return?.();
        }
      },
      async cancel() {
        cancelled.abort();
        await iterator.return?.();
      },
    });
    return new Response(stream, {
      headers: { ...privateHeaders, "content-type": "application/x-ndjson; charset=utf-8" },
    });
  } catch {
    return reply({ error: "unavailable" }, 503);
  }
}
