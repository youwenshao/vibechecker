import { privateJson, requireStaff } from "../../../../lib/server/auth";
import { adminOverview } from "../../../../lib/server/store";
import { reportServiceFailure } from "../../../../lib/telemetry";

export async function GET() {
  try {
    const staff = await requireStaff();
    if (!staff) return privateJson({}, 403);
    const data = await adminOverview();
    return privateJson({ viewerRole: staff.role, ...data });
  } catch {
    await reportServiceFailure("admin");
    return privateJson({}, 503);
  }
}
