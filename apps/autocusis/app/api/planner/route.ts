import { uuid } from "../../../lib/agent/schema.ts";
import { plannerAction } from "../../../lib/planner-contract.ts";
import { signedInViewer } from "../../../lib/server/auth.ts";
import { input, reply, sameOrigin } from "../../../lib/server/http.ts";
import { plannerDatabase } from "../../../lib/server/provider.ts";
import { workspaceData } from "../../../lib/server/workspace.ts";

export async function GET(request: Request) {
  try {
    const query = new URL(request.url).searchParams;
    const conversation = query.get("conversation") ?? undefined;
    const before = query.get("before") ?? undefined;
    if (
      (conversation && !uuid.safeParse(conversation).success) ||
      (before && (!conversation || !/^\d{1,18}$/.test(before)))
    ) {
      return reply({ error: "invalid_input" }, 400);
    }
    const user = await signedInViewer();
    if (!user && conversation) return reply({ error: "sign_in_required" }, 401);
    const state = await workspaceData(plannerDatabase()).view(user?.id, conversation, before);
    return state ? reply(state) : reply({ error: "forbidden" }, 404);
  } catch {
    return reply({ error: "unavailable" }, 503);
  }
}

export async function POST(request: Request) {
  try {
    if (!sameOrigin(request)) return reply({ error: "forbidden" }, 403);
    const action = await input(request, plannerAction);
    if (!action) return reply({ error: "invalid_input" }, 400);
    const user = await signedInViewer();
    if (!user) return reply({ error: "sign_in_required" }, 401);
    const result = await workspaceData(plannerDatabase()).mutate(user, request, action);
    return reply(result, "error" in result ? (result.error === "forbidden" ? 404 : 409) : 200);
  } catch {
    return reply({ error: "unavailable" }, 503);
  }
}
