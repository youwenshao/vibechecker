import { z } from "zod";
import { privateJson, sameOrigin, viewer } from "../../../../lib/server/auth";
import { readBody } from "../../../../lib/server/security";
import { redeemAlphaInvite } from "../../../../lib/server/store";
import { reportServiceFailure } from "../../../../lib/telemetry";

const RedeemInput = z.strictObject({
  code: z.string().trim().regex(/^[A-Za-z0-9_-]{4,40}$/),
});

export async function POST(req: Request) {
  if (!sameOrigin(req)) return privateJson({}, 403);
  let data: z.infer<typeof RedeemInput>;
  try {
    data = RedeemInput.parse(JSON.parse(await readBody(req, 512)));
  } catch {
    return privateJson({ ok: false, reason: "invalid" }, 400);
  }
  try {
    const owner = await viewer();
    if (!owner) return privateJson({ ok: false, reason: "auth_required" }, 401);
    const result = await redeemAlphaInvite(data.code, owner);
    return privateJson(result, result.ok ? 200 : 400);
  } catch {
    await reportServiceFailure("invites");
    return privateJson({}, 503);
  }
}
