import { z } from "zod";
import { courseCode, profile, uuid } from "./agent/schema.ts";
import type {
  Constraints,
  Profile,
  Proposal,
  SavedPlan,
  ToolResult,
  VerifiedText,
} from "./agent/types.ts";
import { locales } from "./locales.ts";

export const authStart = z.strictObject({ locale: locales, token: z.string().min(1).max(2048) });
export const profileDraft = profile.omit({ completed: true }).extend({
  completed: z
    .array(
      z.strictObject({
        code: courseCode,
        units: z.number().min(0).max(999.99).multipleOf(0.01).nullable(),
      }),
    )
    .max(100),
});
const change = z.strictObject({ conversationId: uuid, requestId: uuid });
export const plannerAction = z.discriminatedUnion("action", [
  z.strictObject({ action: z.literal("conversation") }),
  z.strictObject({
    action: z.literal("consent"),
    version: z.string().min(1).max(80),
    accepted: z.boolean(),
  }),
  z.strictObject({ action: z.literal("deleteHistory"), conversationId: uuid.nullable() }),
  z.strictObject({ action: z.literal("deleteProfile") }),
  z.strictObject({
    action: z.literal("decide"),
    conversationId: uuid,
    proposalId: uuid,
    approved: z.boolean(),
  }),
  change.extend({ action: z.literal("profile"), profile: profileDraft }),
  change.extend({
    action: z.literal("removeConstraint"),
    key: z
      .string()
      .regex(/^[a-zA-Z]+(?:-\d{1,2})?$/)
      .max(25),
  }),
]);
export const turnRequest = z.strictObject({
  conversationId: uuid,
  locale: locales,
  requestId: uuid,
  text: z.string().trim().min(1).max(3000),
  turnstileToken: z.string().min(1).max(2048),
});

export type TurnContent = { user: string; reply?: VerifiedText; results: ToolResult[] };
export type HistoryTurn = TurnContent & { id: string; at: string; cursor: string };
export type Pending = { id: string } & (
  | { tool: "update_profile"; arguments: Profile }
  | { tool: "set_constraints"; arguments: Constraints }
  | {
      tool: "save_plan";
      arguments: Extract<Proposal, { tool: "save_plan" }>["arguments"];
      plan: SavedPlan;
    }
);
export type Workspace = {
  signedIn: boolean;
  consent: boolean;
  consentVersion: string;
  catalog: { date: string } | null;
  conversations: { id: string; created_at: string; expires_at: string }[];
  activeId: string | null;
  turns: HistoryTurn[];
  previous: string | null;
  pending: Pending[];
  profile: Profile | null;
  constraints: Constraints | null;
};

/** Parse transcript-like input on the device. Only code and optional units are sent. */
export function parseCompleted(text: string): z.infer<typeof profileDraft>["completed"] | null {
  const parsed: z.infer<typeof profileDraft>["completed"] = [];
  const seen = new Set<string>();
  for (const line of text.normalize("NFKC").trim().split(/\r?\n/)) {
    if (!line.trim()) continue;
    const match = line
      .trim()
      .toUpperCase()
      .match(/^([A-Z][A-Z0-9_]*[A-Z_])\s*(\d{4}[A-Z]?)(?:[\s,]+(\d{1,3}(?:\.\d{1,2})?))?$/);
    if (!match) return null;
    const code = match[1] + match[2];
    if (!courseCode.safeParse(code).success || seen.has(code)) return null;
    seen.add(code);
    parsed.push({ code, units: match[3] === undefined ? null : Number(match[3]) });
    if (parsed.length > 100) return null;
  }
  return parsed;
}

export function constraintKeys(value: Constraints) {
  return [
    ...value.daysOff.map((day) => `day-${day}`),
    ...value.blocked.map((_, index) => `blocked-${index}`),
    ...(value.maxDailyMinutes ? ["maxDailyMinutes"] : []),
    ...(value.openSeats ? ["openSeats"] : []),
    ...(value.dayWeight ? ["dayWeight"] : []),
    ...(value.earlyWeight ? ["earlyWeight"] : []),
    ...(value.lateWeight ? ["lateWeight"] : []),
  ];
}

export function withoutConstraint(value: Constraints, key: string): Constraints | null {
  if (!constraintKeys(value).includes(key)) return null;
  if (key.startsWith("day-"))
    return { ...value, daysOff: value.daysOff.filter((day) => day !== Number(key.slice(4))) };
  if (key.startsWith("blocked-"))
    return {
      ...value,
      blocked: value.blocked.filter((_, index) => index !== Number(key.slice(8))),
    };
  return { ...value, [key]: key === "openSeats" ? false : 0 };
}
