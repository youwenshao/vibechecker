import type { Backend, CheckResult, Mode } from "@vibechecker/contracts";
import { env } from "./security";

export async function rest(path: string, payload?: unknown) {
  const key = env("SUPABASE_SERVICE_ROLE_KEY");
  const response = await fetch(new URL("/rest/v1/" + path, env("SUPABASE_URL")), {
    method: payload === undefined ? "GET" : "POST",
    headers: {
      apikey: key,
      ...(key.startsWith("sb_secret_") ? {} : { authorization: "Bearer " + key }),
      "content-type": "application/json",
    },
    body: payload === undefined ? undefined : JSON.stringify(payload),
    cache: "no-store",
    redirect: "error",
    signal: AbortSignal.timeout(6000),
  });
  if (!response.ok) throw Error("Storage unavailable");
  const raw = await response.text();
  return raw ? JSON.parse(raw) : null;
}

export async function consumeQuota(
  device: string,
  address: string,
  mode: Mode | "coach" | "spaceship",
  member: boolean,
  unlimited = false,
): Promise<boolean> {
  const payload: Record<string, unknown> = {
    p_device: device,
    p_address: address,
    p_mode: mode,
    p_member: member,
  };
  if (unlimited || mode === "coach" || mode === "spaceship") {
    payload.p_unlimited = unlimited;
  }
  return (await rest("rpc/check_quota", payload)) === true;
}

export async function spendRetry(hash: string): Promise<boolean> {
  return (await rest("rpc/use_retry", { p_nonce: hash })) === true;
}
export async function cached(key: string) {
  const rows = await rest(
    `result_cache?select=result,backend&key=eq.${key}&expires_at=gt.${encodeURIComponent(new Date().toISOString())}&limit=1`,
  );
  return rows[0];
}
export async function primaryHeartbeat(version: string): Promise<string | undefined> {
  const rows = await rest(
    `engine_status?select=last_seen&id=eq.primary&engine_version=eq.${encodeURIComponent(version)}&limit=1`,
  );
  return rows[0]?.last_seen;
}
export async function heartbeat(version: string, time: number) {
  // Store the signed time; redelivering a pulse can never extend its lifetime.
  await rest("rpc/record_heartbeat", {
    p_version: version,
    p_time: new Date(time * 1000).toISOString(),
  });
}
export interface Completed {
  owner: string | null;
  envelope: import("./envelope").Envelope | null;
  mode: Mode;
  id: string;
  key: string;
  claimHash: string;
  version: string;
  backend: Backend;
  result: CheckResult;
}
export async function storeCheck(entry: Completed) {
  const payload = {
    p_owner: entry.owner,
    p_envelope: entry.envelope,
    p_id: entry.id,
    p_key: entry.key,
    p_claim_hash: entry.claimHash,
    p_version: entry.version,
    p_backend: entry.backend,
    p_result: entry.result,
    p_mode: entry.mode,
  };
  // The check ID makes a retry safe after an ambiguous network timeout.
  try {
    await rest("rpc/store_account_check", payload);
  } catch {
    await rest("rpc/store_account_check", payload);
  }
}

export type RawEntitlement = {
  role: "user" | "operator" | "admin";
  plan_tier: "free" | "pro" | "unlimited";
  unlimited_access: boolean;
  unlimited_expires_at: string | null;
  effective_unlimited: boolean;
};

export async function getViewerEntitlement(userId: string): Promise<RawEntitlement | null> {
  return (await rest("rpc/get_viewer_entitlement", { p_user: userId })) as RawEntitlement | null;
}

export async function getPublicFlags(): Promise<Record<string, unknown>> {
  return ((await rest("rpc/public_flags", {})) as Record<string, unknown> | null) ?? {};
}

export type FeedbackCounts = Record<string, { interested: number; would_pay: number }>;

export async function getFeedbackSummary(): Promise<FeedbackCounts> {
  return ((await rest("rpc/feature_feedback_summary", {})) as FeedbackCounts | null) ?? {};
}

export async function recordFeatureFeedback(input: {
  featureKey: string;
  userId: string | null;
  deviceHash: string;
  vote: "interested" | "would_pay";
  tierChoice?: string | null;
}) {
  return (await rest("rpc/record_feature_feedback", {
    p_feature_key: input.featureKey,
    p_user_id: input.userId,
    p_device_hash: input.deviceHash,
    p_vote: input.vote,
    p_tier_choice: input.tierChoice ?? null,
  })) as { feature_key: string; interested: number; would_pay: number };
}

export async function redeemAlphaInvite(code: string, userId: string) {
  return (await rest("rpc/redeem_alpha_invite", {
    p_code: code,
    p_user_id: userId,
  })) as { ok: boolean; reason?: string; plan_tier?: string; unlimited_expires_at?: string | null };
}

export async function adminOverview() {
  return await rest("rpc/admin_overview", {});
}

export async function adminLookupUser(email: string) {
  return await rest("rpc/admin_lookup_user", { p_email: email });
}

export async function adminUpdateProfile(input: {
  actorId: string;
  targetId: string;
  role?: "user" | "operator" | "admin" | null;
  planTier: "free" | "pro" | "unlimited";
  unlimited: boolean;
  unlimitedExpiresAt: string | null;
}) {
  return await rest("rpc/admin_update_profile", {
    p_actor: input.actorId,
    p_target: input.targetId,
    p_role: input.role ?? null,
    p_plan_tier: input.planTier,
    p_unlimited: input.unlimited,
    p_unlimited_expires_at: input.unlimitedExpiresAt,
  });
}

export async function adminUpsertConfig(input: {
  actorId: string;
  key: string;
  value: unknown;
  description?: string | null;
}) {
  return await rest("rpc/admin_upsert_config", {
    p_actor: input.actorId,
    p_key: input.key,
    p_value: input.value,
    p_description: input.description ?? null,
  });
}

export async function adminCreateInvite(input: {
  actorId: string;
  code: string;
  label: string;
  maxUses: number;
  unlimitedDays: number;
  expiresAt?: string | null;
}) {
  return await rest("rpc/admin_create_invite", {
    p_actor: input.actorId,
    p_code: input.code,
    p_label: input.label,
    p_max_uses: input.maxUses,
    p_unlimited_days: input.unlimitedDays,
    p_expires_at: input.expiresAt ?? null,
  });
}

export async function adminRevokeInvite(actorId: string, code: string) {
  return await rest("rpc/admin_revoke_invite", { p_actor: actorId, p_code: code });
}
