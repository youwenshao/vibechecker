import { z } from "zod";
import { privateJson, requireStaff, sameOrigin } from "../../../../lib/server/auth";
import { readBody } from "../../../../lib/server/security";
import { adminCreateInvite, adminRevokeInvite } from "../../../../lib/server/store";
import { reportServiceFailure } from "../../../../lib/telemetry";

const InviteCommand = z.discriminatedUnion("action", [
  z.strictObject({
    action: z.literal("create"),
    code: z.string().trim().regex(/^[A-Za-z0-9_-]{4,40}$/),
    label: z.string().max(80).default(""),
    maxUses: z.number().int().min(1).max(1000).default(25),
    unlimitedDays: z.number().int().min(1).max(365).default(30),
  }),
  z.strictObject({
    action: z.literal("revoke"),
    code: z.string().trim().regex(/^[A-Za-z0-9_-]{4,40}$/),
  }),
]);

export async function POST(req: Request) {
  if (!sameOrigin(req)) return privateJson({}, 403);
  const staff = await requireStaff();
  if (!staff) return privateJson({}, 403);

  let cmd: z.infer<typeof InviteCommand>;
  try {
    cmd = InviteCommand.parse(JSON.parse(await readBody(req, 2048)));
  } catch {
    return privateJson({ code: "invalid_request" }, 400);
  }

  try {
    if (cmd.action === "create") {
      const invite = await adminCreateInvite({
        actorId: staff.id,
        code: cmd.code,
        label: cmd.label,
        maxUses: cmd.maxUses,
        unlimitedDays: cmd.unlimitedDays,
      });
      return privateJson({ invite });
    }
    const revoked = await adminRevokeInvite(staff.id, cmd.code);
    return privateJson({ revoked });
  } catch {
    await reportServiceFailure("admin");
    return privateJson({}, 503);
  }
}
