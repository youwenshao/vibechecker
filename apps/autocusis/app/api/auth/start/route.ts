import { authStart } from "../../../../lib/planner-contract.ts";
import { plannerAuth } from "../../../../lib/server/auth.ts";
import { input, reply, sameOrigin } from "../../../../lib/server/http.ts";
import { plannerOrigin, verifyPlannerChallenge } from "../../../../lib/server/provider.ts";

export async function POST(request: Request) {
  try {
    if (!sameOrigin(request)) return reply({ error: "forbidden" }, 403);
    const form = await input(request, authStart);
    if (!form) return reply({ error: "invalid_input" }, 400);
    if (!(await verifyPlannerChallenge(form.token, "autocusis_auth", request.signal))) {
      return reply({ error: "turnstile_required" }, 403);
    }
    const callback = new URL("/api/auth/callback", plannerOrigin());
    callback.searchParams.set("locale", form.locale);
    const { data, error } = await (await plannerAuth()).auth.signInWithOAuth({
      provider: "google",
      options: { redirectTo: callback.href, skipBrowserRedirect: true },
    });
    if (error || !data.url) return reply({ error: "auth_failed" }, 400);
    return reply({ url: data.url });
  } catch {
    return reply({ error: "unavailable" }, 503);
  }
}
