import { jsonSchema } from "ai";
import { z } from "zod";

export const uuid = z.uuid();
export const termCode = z.string().regex(/^\d{4}$/);
export const courseCode = z
  .string()
  .regex(/^[A-Z][A-Z0-9_]*[A-Z_]\d{4}[A-Z]?$/)
  .max(21);
const courseCodes = z.array(courseCode).max(12);
const units = z.number().min(0).max(999.99).multipleOf(0.01);
const weekday = z.int().min(1).max(7);
const minute = z.int().min(0).max(1439);
const weight = z.int().min(0).max(100);
export const profile = z.strictObject({
  programme: z.enum(["aist", "csci", "chll", "unknown"]),
  intake: z.enum(["2025-26", "2026-27", "unknown"]),
  college: z.enum(["new-asia", "unknown"]),
  completed: z
    .array(z.strictObject({ code: courseCode, units, termCode: z.string().regex(/^(?:\d{4})?$/) }))
    .max(100),
});
export const constraints = z
  .strictObject({
    daysOff: z.array(weekday).max(7),
    blocked: z
      .array(z.strictObject({ weekday, startMinute: minute, endMinute: z.int().min(1).max(1440) }))
      .max(16),
    maxDailyMinutes: z.int().min(0).max(1440),
    openSeats: z.boolean(),
    dayWeight: weight,
    earlyBefore: minute,
    earlyWeight: weight,
    lateAfter: minute,
    lateWeight: weight,
  })
  .refine(({ blocked }) => blocked.every((block) => block.startMinute < block.endMinute));
export const toolInputs = {
  search_courses: z.strictObject({ query: z.string().trim().min(2).max(120) }),
  get_course: z.strictObject({
    code: z
      .string()
      .regex(/^[A-Z][A-Z0-9_]*[A-Z_](?:\d{4}[A-Z]?|EXEMPT)$/)
      .max(22),
  }),
  solve_term: z.strictObject({
    termCode,
    courses: z
      .array(
        z.strictObject({
          code: courseCode,
          classNumbers: z.array(z.string().regex(/^\d{1,12}$/)).max(8),
        }),
      )
      .min(1)
      .max(8),
    constraints,
  }),
  plan_degree: z.strictObject({
    terms: z
      .array(
        z.strictObject({
          code: termCode,
          academicYear: z.int().min(2000).max(2099),
          session: z.enum(["term1", "term2", "summer"]),
        }),
      )
      .min(1)
      .max(8),
    requiredCourses: courseCodes,
    electivePool: courseCodes,
  }),
  audit_progress: z.strictObject({}),
  explain_requirement: z.strictObject({ id: z.string().regex(/^[a-zA-Z0-9._-]{1,80}$/) }),
  update_profile: profile,
  set_constraints: constraints,
  save_plan: z.strictObject({ resultId: uuid }),
};

export const turnInput = z.strictObject({
  requestId: uuid,
  text: z.string().trim().min(1).max(3000),
  turnstileToken: z.string().min(1).max(2048),
});
export const approvalInput = z.strictObject({ proposalId: uuid, approved: z.boolean() });
export const historyInput = z
  .array(
    z.strictObject({
      role: z.enum(["user", "assistant"]),
      content: z.string().max(1500),
    }),
  )
  .max(6);

// DeepSeek beta does not accept string-length and array-size keywords.
// Keep those limits in the server validator.
function deepSeekSchema(value: unknown): unknown {
  if (Array.isArray(value)) return value.map(deepSeekSchema);
  if (!value || typeof value !== "object") return value;
  const unsupported = new Set(["$schema", "minLength", "maxLength", "minItems", "maxItems"]);
  return Object.fromEntries(
    Object.entries(value).flatMap(([key, entry]) =>
      unsupported.has(key) ? [] : [[key, deepSeekSchema(entry)]],
    ),
  );
}

export function strictInput<T extends z.ZodType>(schema: T) {
  return jsonSchema<z.output<T>>(
    deepSeekSchema(z.toJSONSchema(schema, { io: "input" })) as Parameters<typeof jsonSchema>[0],
    {
      validate(value) {
        const result = schema.safeParse(value);
        return result.success
          ? { success: true, value: result.data }
          : { success: false, error: new Error("Invalid planner arguments") };
      },
    },
  );
}
