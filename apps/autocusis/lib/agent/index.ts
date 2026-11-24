import type { SupabaseClient } from "@supabase/supabase-js";
import { env } from "@vibechecker/server-kit";
import { plannerViewer } from "../server/auth.ts";
import {
  consentVersion,
  plannerDatabase,
  plannerOrigin,
  plannerUnverifiedBeta,
  testModelFetch,
  verifyPlannerChallenge,
} from "../server/provider.ts";
import { plannerDeepSeek, providerUserId, turnReservation } from "./deepseek.ts";
import { createTurnRunner, type RunnerDependencies } from "./runner.ts";
import { supabasePlanner } from "./supabase.ts";
import type { Viewer } from "./types.ts";

export type { Conversation, TurnEvent, ApprovalStatus } from "./types.ts";

/** Server-only entry point. The token callback may read the planner's own auth cookie. */
export function createAutoCusisAgent(
  options: (
    | { getAccessToken(request: Request): Promise<string | undefined> }
    | { authenticate(request: Request): Promise<Viewer | null> }
  ) & { client?: SupabaseClient; sealHistory?: RunnerDependencies["sealHistory"] },
) {
  const client = options.client ?? plannerDatabase();
  const origin = plannerOrigin();
  const activeConsent = consentVersion();
  const db = client.schema("cusis");
  const modelFetch = testModelFetch();
  const authenticate = async (request: Request) => {
    if ("authenticate" in options) return options.authenticate(request);
    const token = await options.getAccessToken(request);
    if (!token) return null;
    const { data, error } = await client.auth.getUser(token);
    if (error?.status === 401 || error?.status === 403) return null;
    if (error) throw new Error("Planner account unavailable");
    const user = data.user;
    return user && !user.is_anonymous ? plannerViewer(user) : null;
  };
  const runner = createTurnRunner({
    ...supabasePlanner(client),
    origin,
    consentVersion: activeConsent,
    authenticate,
    model: plannerDeepSeek(modelFetch),
    rulesMode: modelFetch || plannerUnverifiedBeta() ? "draft" : "production",
    userPseudonym: providerUserId,
    globalLimit: Number(env("AUTOCUSIS_GLOBAL_TURN_LIMIT")),
    dailyTokenLimit: Number(process.env.AUTOCUSIS_DAILY_TOKEN_LIMIT || 2 * turnReservation),
    sealHistory: options.sealHistory,
    verifyTurnstile: (token, signal) => verifyPlannerChallenge(token, "autocusis_turn", signal),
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
      if (version !== activeConsent || typeof accepted !== "boolean")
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
