import { readBody } from "@vibechecker/server-kit";
import type { z } from "zod";
import { plannerOrigin } from "./provider.ts";

export const privateHeaders = { "cache-control": "private, no-store" };
export function reply(data: object, status = 200) {
  return Response.json(data, { status, headers: privateHeaders });
}
export function sameOrigin(request: Request) {
  return (
    request.headers.get("origin") === plannerOrigin() &&
    request.headers.get("content-type")?.split(";")[0] === "application/json"
  );
}
export async function input<T extends z.ZodType>(
  request: Request,
  schema: T,
  limit = 16_384,
): Promise<z.output<T> | null> {
  try {
    const result = schema.safeParse(JSON.parse(await readBody(request, limit)));
    return result.success ? result.data : null;
  } catch {
    return null;
  }
}
