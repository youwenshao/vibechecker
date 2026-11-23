import { createClient } from "@supabase/supabase-js";
import { env } from "@vibechecker/server-kit";
import { plannerDeepSeek, providerUserId, turnReservation } from "./deepseek.ts";
import { createTurnRunner } from "./runner.ts";
import { supabasePlanner } from "./supabase.ts";

export type { Conversation, TurnEvent, ApprovalStatus } from "./types.ts";

/** Server-only entry point. The token callback may read the planner's own auth cookie. */
export function createAutoCusisAgent(options: {
  getAccessToken(request: Request): Promise<string | undefined>;
}) {
  const client = createClient(env("AUTOCUSIS_SUPABASE_URL"), env("AUTOCUSIS_SUPABASE_SECRET_KEY"), {
    auth: { persistSession: false, autoRefreshToken: false, detectSessionInUrl: false },
    global: {
      fetch(input, init) {
        const timeout = AbortSignal.timeout(8000);
        const signal = init?.signal ? AbortSignal.any([timeout, init.signal]) : timeout;
        return fetch(input, { ...init, signal, cache: "no-store", redirect: "error" });
      },
    },
  });
  const origin = new URL(env("AUTOCUSIS_ORIGIN")).origin;
  const consentVersion = env("AUTOCUSIS_CONSENT_VERSION");
  const db = client.schema("cusis");
  const siteverifySecret = env("AUTOCUSIS_TURNSTILE_SECRET");
  const siteverifyHost = new URL(origin).hostname;
  async function authenticate(request: Request) {
    const token = await options.getAccessToken(request);
    if (!token) return null;
    const { data, error } = await client.auth.getUser(token);
    if (error?.status === 401 || error?.status === 403) return null;
    if (error) throw new Error("Planner account unavailable");
    const user = data.user;
    if (!user) return null;
    const identifiers = [
      user.email,
      user.phone,
      user.user_metadata.full_name,
      user.user_metadata.name,
    ].filter((part): part is string => typeof part === "string" && part.length <= 254);
    return { id: user.id, identifiers };
  }
  const runner = createTurnRunner({
    ...supabasePlanner(client),
    origin,
    consentVersion,
    authenticate,
    model: plannerDeepSeek(),
    userPseudonym: providerUserId,
    globalLimit: Number(env("AUTOCUSIS_GLOBAL_TURN_LIMIT")),
    dailyTokenLimit: Number(process.env.AUTOCUSIS_DAILY_TOKEN_LIMIT || 2 * turnReservation),
    async verifyTurnstile(token, signal) {
      const response = await fetch("https://challenges.cloudflare.com/turnstile/v0/siteverify", {
        method: "POST",
        body: new URLSearchParams({ secret: siteverifySecret, response: token }),
        signal: AbortSignal.any([signal, AbortSignal.timeout(8000)]),
        redirect: "error",
        cache: "no-store",
      });
      if (!response.ok) throw new Error("Planner verification unavailable");
      const result = await response.json();
      return (
        result.success === true &&
        result.action === "autocusis_turn" &&
        result.hostname === siteverifyHost
      );
    },
  });

  async function setupViewer(request: Request) {
    if (request.method !== "POST" || request.headers.get("origin") !== origin)
      throw new Error("Invalid planner origin");
    const viewer = await authenticate(request);
    if (!viewer) throw new Error("Planner account required");
    return viewer.id;
  }
  return {
    ...runner,
    async createConversation(request: Request) {
      const owner = await setupViewer(request);
      const { data, error } = await db
        .from("conversations")
        .insert({ owner_id: owner })
        .select("id")
        .single();
      if (error) throw new Error("Planner conversation unavailable");
      return data.id as string;
    },
    async setConsent(request: Request, version: string, accepted: boolean) {
      if (version !== consentVersion || typeof accepted !== "boolean")
        throw new Error("Invalid planner consent");
      const owner = await setupViewer(request);
      const { error } = await db.rpc("set_agent_consent", {
        p_owner: owner,
        p_version: version,
        p_accepted: accepted,
      });
      if (error) throw new Error("Planner consent unavailable");
    },
  };
}
