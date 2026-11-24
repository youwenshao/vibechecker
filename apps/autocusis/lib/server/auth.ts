import { createServerClient } from "@supabase/ssr";
import { env } from "@vibechecker/server-kit";
import { cookies } from "next/headers";
import type { User } from "@supabase/supabase-js";
import { plannerOrigin, serverFetch } from "./provider.ts";

export async function plannerAuth() {
  const jar = await cookies();
  return createServerClient(
    env("AUTOCUSIS_SUPABASE_URL"),
    env("AUTOCUSIS_SUPABASE_PUBLISHABLE_KEY"),
    {
      cookieOptions: {
        name: "autocusis_session",
        httpOnly: true,
        secure: plannerOrigin().startsWith("https:"),
        sameSite: "lax",
        path: "/",
      },
      cookies: {
        getAll: () => jar.getAll(),
        setAll: (changed) => {
          for (const { name, value, options } of changed) jar.set(name, value, options);
        },
      },
      global: { fetch: serverFetch },
    },
  );
}

export function plannerViewer(user: User) {
  const identifiers = [
    user.email,
    user.phone,
    user.user_metadata?.full_name,
    user.user_metadata?.name,
  ].filter((part): part is string => typeof part === "string" && part.length <= 254);
  return { id: user.id, identifiers };
}

export async function signedInViewer() {
  const auth = await plannerAuth();
  const { data, error } = await auth.auth.getUser();
  if (error?.name === "AuthSessionMissingError" || error?.status === 401 || error?.status === 403)
    return null;
  if (error) throw new Error("Planner account unavailable");
  return data.user && !data.user.is_anonymous ? plannerViewer(data.user) : null;
}
