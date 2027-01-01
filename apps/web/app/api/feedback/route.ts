import { NextRequest } from "next/server";
import { z } from "zod";
import { privateJson, sameOrigin, viewer } from "../../../lib/server/auth";
import { deviceIdentity, digest, readBody } from "../../../lib/server/security";
import { getFeedbackSummary, recordFeatureFeedback } from "../../../lib/server/store";
import { reportServiceFailure } from "../../../lib/telemetry";

const FeedbackInput = z.strictObject({
  featureKey: z.enum([
    "lecture_notes",
    "brainrot_video",
    "autocusis",
    "spaceship_studio",
    "rhetorical_coach",
    "semester_pass",
    "pro_monthly",
  ]),
  vote: z.enum(["interested", "would_pay"]),
  tierChoice: z.string().max(40).optional(),
});

export async function GET() {
  try {
    const summary = await getFeedbackSummary();
    return privateJson({ summary });
  } catch {
    await reportServiceFailure("feedback");
    return privateJson({ summary: {} }, 200);
  }
}

export async function POST(req: NextRequest) {
  if (!sameOrigin(req)) return privateJson({}, 403);
  let data: z.infer<typeof FeedbackInput>;
  try {
    data = FeedbackInput.parse(JSON.parse(await readBody(req, 1024)));
  } catch {
    return privateJson({ code: "invalid_request" }, 400);
  }
  try {
    const owner = await viewer();
    const device = deviceIdentity(req.cookies.get("vc_device")?.value);
    const counts = await recordFeatureFeedback({
      featureKey: data.featureKey,
      userId: owner,
      deviceHash: digest("feedback", device.id),
      vote: data.vote,
      tierChoice: data.tierChoice ?? null,
    });
    const response = privateJson({ ok: true, counts });
    response.cookies.set("vc_device", device.cookie, {
      httpOnly: true,
      sameSite: "lax",
      path: "/",
      secure: req.nextUrl.protocol === "https:",
      maxAge: 86400 * 365,
    });
    return response;
  } catch {
    await reportServiceFailure("feedback");
    return privateJson({}, 503);
  }
}
