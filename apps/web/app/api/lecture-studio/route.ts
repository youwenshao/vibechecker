import { isIP } from "node:net";
import { NextRequest, NextResponse } from "next/server";
import { viewerEntitlement } from "../../../lib/server/auth";
import { LectureStudioRequest, LlmError, requestLectureStudio } from "../../../lib/server/llm";
import { deviceIdentity, digest, readBody } from "../../../lib/server/security";
import { consumeQuota, getPublicFlags } from "../../../lib/server/store";
import { reportServiceFailure } from "../../../lib/telemetry";

export const runtime = "nodejs";
export const maxDuration = 45;

function error(code: string, status: number) {
  return NextResponse.json(
    { code },
    { status, headers: { "cache-control": "private, no-store" } },
  );
}

export async function POST(req: NextRequest) {
  let input;
  try {
    const body = JSON.parse(await readBody(req, 40_960));
    input = LectureStudioRequest.parse(body);
  } catch (exc) {
    return error(
      exc instanceof RangeError ? "too_long" : "invalid_request",
      exc instanceof RangeError ? 413 : 400,
    );
  }

  try {
    const flags = await getPublicFlags().catch(() => ({} as Record<string, unknown>));
    if (flags.lecture_preview_enabled === false) {
      return error("disabled", 403);
    }

    const entitlement = await viewerEntitlement();
    const device = deviceIdentity(req.cookies.get("vc_device")?.value);
    const forwarded = process.env.VERCEL
      ? req.headers.get("x-vercel-forwarded-for")?.split(",")[0]?.trim()
      : undefined;
    const ip = forwarded && isIP(forwarded) ? forwarded : "unknown";

    const allowed = await consumeQuota(
      digest("quota", device.id),
      digest("ip", ip),
      "coach",
      Boolean(entitlement?.id),
      Boolean(entitlement?.unlimited),
    );
    if (!allowed) return error("quota", 429);

    const generated = await requestLectureStudio(input, req.signal);
    const res = NextResponse.json(generated, {
      status: 200,
      headers: {
        "cache-control": "private, no-store",
        "x-content-type-options": "nosniff",
      },
    });
    res.cookies.set("vc_device", device.cookie, {
      httpOnly: true,
      secure: req.nextUrl.protocol === "https:",
      sameSite: "lax",
      path: "/",
      maxAge: 86400 * 365,
    });
    return res;
  } catch (err) {
    if (err instanceof LlmError && err.code === "unconfigured") {
      return error("unconfigured", 503);
    }
    await reportServiceFailure("lecture");
    return error("unavailable", 503);
  }
}
