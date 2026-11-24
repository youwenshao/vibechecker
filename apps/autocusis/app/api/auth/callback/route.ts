import { NextResponse } from "next/server";
import { localeOf } from "../../../../lib/locales.ts";
import { plannerAuth } from "../../../../lib/server/auth.ts";
import { privateHeaders } from "../../../../lib/server/http.ts";
import { plannerOrigin } from "../../../../lib/server/provider.ts";

export async function GET(request: Request) {
  const url = new URL(request.url);
  const locale = localeOf(url.searchParams.get("locale"));
  const destination = new URL(`/${locale}`, plannerOrigin());
  const code = url.searchParams.get("code");
  try {
    if (!code || code.length > 2048) throw new Error("Invalid sign-in code");
    const result = await (await plannerAuth()).auth.exchangeCodeForSession(code);
    if (result.error) throw new Error("Sign-in rejected");
  } catch {
    destination.searchParams.set("auth", "failed");
  }
  return NextResponse.redirect(destination, { headers: privateHeaders });
}
