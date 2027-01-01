import { z } from "zod";
import { privateJson, requireAdmin, sameOrigin } from "../../../../lib/server/auth";
import { readBody } from "../../../../lib/server/security";
import { adminUpsertConfig } from "../../../../lib/server/store";
import { reportServiceFailure } from "../../../../lib/telemetry";

const FlagUpdate = z.discriminatedUnion("key", [
  z.strictObject({
    key: z.enum([
      "coach_enabled",
      "spaceship_enabled",
      "lecture_preview_enabled",
      "autocusis_preview_enabled",
    ]),
    value: z.boolean(),
  }),
  z.strictObject({
    key: z.literal("quotas"),
    value: z.strictObject({
      anon_quick: z.number().int().min(0).max(1000),
      anon_deep: z.number().int().min(0).max(1000),
      member_quick: z.number().int().min(0).max(1000),
      member_deep: z.number().int().min(0).max(1000),
      member_coach: z.number().int().min(0).max(1000),
      member_spaceship: z.number().int().min(0).max(1000),
    }),
  }),
]);

export async function POST(req: Request) {
  if (!sameOrigin(req)) return privateJson({}, 403);
  const admin = await requireAdmin();
  if (!admin) return privateJson({}, 403);

  let data: z.infer<typeof FlagUpdate>;
  try {
    data = FlagUpdate.parse(JSON.parse(await readBody(req, 2048)));
  } catch {
    return privateJson({ code: "invalid_request" }, 400);
  }

  try {
    const updated = await adminUpsertConfig({
      actorId: admin.id,
      key: data.key,
      value: data.value,
    });
    return privateJson({ updated });
  } catch {
    await reportServiceFailure("admin");
    return privateJson({}, 503);
  }
}
