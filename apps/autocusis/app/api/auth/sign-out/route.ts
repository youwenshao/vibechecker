import { plannerAuth } from "../../../../lib/server/auth.ts";
import { reply, sameOrigin } from "../../../../lib/server/http.ts";

export async function POST(request: Request) {
  try {
    if (!sameOrigin(request)) return reply({ error: "forbidden" }, 403);
    const { error } = await (await plannerAuth()).auth.signOut({ scope: "local" });
    return error ? reply({ error: "unavailable" }, 503) : reply({ signedOut: true });
  } catch {
    return reply({ error: "unavailable" }, 503);
  }
}
