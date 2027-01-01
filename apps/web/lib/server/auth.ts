import { createServerClient } from "@supabase/ssr";
import { cookies } from "next/headers";
import { NextResponse } from "next/server";
import { env } from "./security";
import { getViewerEntitlement } from "./store";

export type Role = "user" | "operator" | "admin";
export type PlanTier = "free" | "pro" | "unlimited";
export type ViewerEntitlement = {
  id: string;
  role: Role;
  planTier: PlanTier;
  unlimited: boolean;
  unlimitedExpiresAt: string | null;
};

export async function authClient() {
  const jar = await cookies();
  return createServerClient(env("SUPABASE_URL"), env("SUPABASE_PUBLISHABLE_KEY"), {
    cookieOptions: {
      httpOnly: true,
      secure: process.env.APP_ORIGIN?.startsWith("https://"),
      sameSite: "lax",
      path: "/",
    },
    cookies: {
      getAll: () => jar.getAll(),
      setAll: (changed) => {
        for (const { name, value, options } of changed) jar.set(name, value, options);
      },
    },
  });
}

export async function viewer() {
  if (!process.env.SUPABASE_PUBLISHABLE_KEY) return null;
  const client = await authClient();
  const { data, error } = await client.auth.getUser();
  if (
    error &&
    error.name !== "AuthSessionMissingError" &&
    error.status !== 401 &&
    error.status !== 403
  )
    throw Error("Account unavailable");
  return data.user?.id ?? null;
}

export async function viewerEntitlement(): Promise<ViewerEntitlement | null> {
  const id = await viewer();
  if (!id) return null;
  try {
    const raw = await getViewerEntitlement(id);
    if (!raw) {
      return { id, role: "user", planTier: "free", unlimited: false, unlimitedExpiresAt: null };
    }
    return {
      id,
      role: raw.role,
      planTier: raw.plan_tier,
      unlimited: Boolean(raw.effective_unlimited),
      unlimitedExpiresAt: raw.unlimited_expires_at ?? null,
    };
  } catch {
    return { id, role: "user", planTier: "free", unlimited: false, unlimitedExpiresAt: null };
  }
}

async function mfaSatisfied(): Promise<boolean> {
  if (process.env.REQUIRE_ADMIN_MFA !== "true") return true;
  const client = await authClient();
  const { data } = await client.auth.mfa.getAuthenticatorAssuranceLevel();
  return data?.currentLevel === "aal2";
}

export async function requireStaff(): Promise<ViewerEntitlement | null> {
  const ent = await viewerEntitlement();
  if (!ent || (ent.role !== "admin" && ent.role !== "operator")) return null;
  if (!(await mfaSatisfied())) return null;
  return ent;
}

export async function requireAdmin(): Promise<ViewerEntitlement | null> {
  const ent = await viewerEntitlement();
  if (!ent || ent.role !== "admin") return null;
  if (!(await mfaSatisfied())) return null;
  return ent;
}

export function privateJson(data: unknown, status = 200) {
  return NextResponse.json(data, { status, headers: { "cache-control": "private, no-store" } });
}
export function sameOrigin(req: Request) {
  return (
    req.headers.get("origin") === appOrigin(req) &&
    req.headers.get("content-type")?.split(";")[0] === "application/json"
  );
}
export function appOrigin(req: Request) {
  return new URL(process.env.APP_ORIGIN || req.url).origin;
}
