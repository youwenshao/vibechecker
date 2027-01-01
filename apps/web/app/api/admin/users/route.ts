import { z } from "zod";
import { privateJson, requireStaff, sameOrigin } from "../../../../lib/server/auth";
import { readBody } from "../../../../lib/server/security";
import { adminLookupUser, adminUpdateProfile } from "../../../../lib/server/store";
import { reportServiceFailure } from "../../../../lib/telemetry";

const UserCommand = z.discriminatedUnion("action", [
  z.strictObject({ action: z.literal("lookup"), email: z.email().max(320) }),
  z.strictObject({
    action: z.literal("update"),
    targetId: z.uuid(),
    role: z.enum(["user", "operator", "admin"]).optional(),
    planTier: z.enum(["free", "pro", "unlimited"]),
    unlimitedAccess: z.boolean(),
    unlimitedDays: z.number().int().min(1).max(365).nullable().optional(),
  }),
]);

export async function POST(req: Request) {
  if (!sameOrigin(req)) return privateJson({}, 403);
  const staff = await requireStaff();
  if (!staff) return privateJson({}, 403);

  let cmd: z.infer<typeof UserCommand>;
  try {
    cmd = UserCommand.parse(JSON.parse(await readBody(req, 2048)));
  } catch {
    return privateJson({ code: "invalid_request" }, 400);
  }

  try {
    if (cmd.action === "lookup") {
      const user = await adminLookupUser(cmd.email);
      return privateJson({ user });
    }
    if (cmd.role !== undefined && staff.role !== "admin") {
      return privateJson({ code: "admin_required" }, 403);
    }
    const expiresAt =
      cmd.unlimitedAccess && cmd.unlimitedDays
        ? new Date(Date.now() + cmd.unlimitedDays * 86_400_000).toISOString()
        : null;
    const updated = await adminUpdateProfile({
      actorId: staff.id,
      targetId: cmd.targetId,
      role: cmd.role ?? null,
      planTier: cmd.planTier,
      unlimited: cmd.unlimitedAccess,
      unlimitedExpiresAt: expiresAt,
    });
    return privateJson({ updated });
  } catch {
    await reportServiceFailure("admin");
    return privateJson({}, 503);
  }
}
