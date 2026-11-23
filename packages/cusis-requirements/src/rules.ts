import { z } from "zod";

export const courseCode = z.string().regex(/^[A-Z][A-Z0-9_]*[A-Z_]\d{4}[A-Z]?$/);
const label = z.string().trim().min(1);
const key = z.string().regex(/^[a-z0-9][a-z0-9-]+$/);
export const units = z.number().nonnegative().max(999.99).multipleOf(0.01);
const count = z.int().nonnegative();
const firstUnit = units.positive();

const sourceSchema = z.strictObject({
  url: z.url({ protocol: /^https$/ }),
  page: z.union([z.int().positive(), label]),
});
const metadataSchema = z.strictObject({
  id: key,
  title: label,
  source: sourceSchema,
  verifiedBy: label.nullable(),
  verifiedAt: z.iso.date().nullable(),
});

const selectorSchema = z
  .strictObject({
    all: z.literal(true).optional(),
    codes: z.array(courseCode).min(1).optional(),
    patterns: z
      .array(
        z
          .strictObject({
            subject: z.string().regex(/^[A-Z][A-Z0-9_]+$/),
            minLevel: z.int().min(0).max(9).optional(),
            maxLevel: z.int().min(0).max(9).optional(),
          })
          .refine((pattern) => (pattern.minLevel ?? 0) <= (pattern.maxLevel ?? 9)),
      )
      .min(1)
      .optional(),
  })
  .refine((value) => value.all || value.codes || value.patterns, "Specify matching courses");

const unitShape = {
  kind: z.literal("chooseUnits"),
  from: selectorSchema,
  minUnits: units,
  minCourses: count.optional(),
  distinctTerms: z.int().positive().optional(),
  exclude: selectorSchema.optional(),
  excludeFor: z.array(z.strictObject({ programme: key, from: selectorSchema })).optional(),
  caps: z
    .array(z.strictObject({ from: selectorSchema, maxUnits: units, maxCourses: count.optional() }))
    .optional(),
  buckets: z
    .array(
      z
        .strictObject({
          from: selectorSchema,
          minUnits: firstUnit.optional(),
          minCourses: z.int().positive().optional(),
          minCourseUnits: firstUnit.optional(),
        })
        .refine((bucket) => bucket.minUnits || bucket.minCourses),
    )
    .optional(),
};
const unitsSchema = z.strictObject(unitShape);

export type Source = z.infer<typeof sourceSchema>;
export type Selector = z.infer<typeof selectorSchema>;
export type UnitRule = z.infer<typeof unitsSchema>;
type Metadata = z.infer<typeof metadataSchema>;
export type Rule = Metadata &
  (
    | { kind: "allOf" | "anyOf"; children: Rule[] }
    | { kind: "course"; code: string }
    | { kind: "equivalent"; codes: string[] }
    | { kind: "manual"; note: string }
    | UnitRule
  );

const ruleSchema: z.ZodType<Rule> = z.lazy(() =>
  z.union([
    metadataSchema.extend({
      kind: z.enum(["allOf", "anyOf"]),
      children: z.array(ruleSchema).min(1),
    }),
    metadataSchema.extend({ kind: z.literal("course"), code: courseCode }),
    metadataSchema.extend({
      kind: z.literal("equivalent"),
      codes: z
        .array(courseCode)
        .min(2)
        .refine((codes) => new Set(codes).size === codes.length),
    }),
    metadataSchema.extend({ kind: z.literal("manual"), note: label }),
    metadataSchema
      .extend(unitShape)
      .refine(
        (rule) =>
          rule.minUnits > 0 || !!rule.minCourses || !!rule.buckets?.length || !!rule.distinctTerms,
        "Specify a unit or course requirement",
      ),
  ]),
);

const intakeSchema = z.enum(["2025-26", "2026-27"]);
export type Intake = z.infer<typeof intakeSchema>;
const setSchema = z.strictObject({
  schemaVersion: z.literal(1),
  revision: z.int().positive(),
  id: key,
  title: label,
  intake: intakeSchema,
  programmeNames: z.array(label).optional(),
  requirements: ruleSchema,
  overlays: z.array(ruleSchema).optional(),
});
export type RequirementSet = z.infer<typeof setSchema>;

export function visitRules(rule: Rule, visit: (rule: Rule) => void) {
  visit(rule);
  if ("children" in rule) for (const child of rule.children) visitRules(child, visit);
}

export function parseRequirementSet(
  input: unknown,
  mode: "production" | "draft" = "production",
): RequirementSet {
  const set = setSchema.parse(input);
  const ids = new Set<string>();
  for (const root of [set.requirements, ...(set.overlays ?? [])]) {
    visitRules(root, (rule) => {
      if (ids.has(rule.id)) throw new Error("Duplicate rule " + rule.id);
      ids.add(rule.id);
      if ((rule.verifiedBy === null) !== (rule.verifiedAt === null))
        throw new Error("Incomplete review for " + rule.id);
      if (rule.verifiedBy === null && mode === "production")
        throw new Error("Unreviewed rule " + rule.id);
    });
  }
  return set;
}

export function matchesCourse(code: string, selector: Selector): boolean {
  if (selector.all || selector.codes?.includes(code)) return true;
  const match = code.match(/^(.+?)(\d)\d{3}[A-Z]?$/);
  if (!match) return false;
  const level = Number(match[2]);
  return (
    selector.patterns?.some(
      (pattern) =>
        pattern.subject === match[1] &&
        level >= (pattern.minLevel ?? 0) &&
        level <= (pattern.maxLevel ?? 9),
    ) ?? false
  );
}

export function matchesUnitRule(
  code: string,
  rule: UnitRule,
  programmes: ReadonlySet<string>,
): boolean {
  return (
    matchesCourse(code, rule.from) &&
    !(rule.exclude && matchesCourse(code, rule.exclude)) &&
    !rule.excludeFor?.some(
      (entry) => programmes.has(entry.programme) && matchesCourse(code, entry.from),
    )
  );
}

export function unitHundredths(value: number): number {
  return Math.round(units.parse(value) * 100);
}

export const termPolicySchema = z
  .strictObject({
    schemaVersion: z.literal(1),
    revision: z.int().positive(),
    intake: intakeSchema,
    source: sourceSchema,
    regularMin: firstUnit,
    regularMax: firstUnit,
    summerMax: firstUnit,
    annualMax: firstUnit,
    firstProbationMax: firstUnit,
    extendedProbationMax: firstUnit,
  })
  .refine(
    (policy) =>
      policy.regularMin <= policy.extendedProbationMax &&
      policy.extendedProbationMax <= policy.firstProbationMax &&
      policy.firstProbationMax <= policy.regularMax &&
      policy.regularMax <= policy.annualMax &&
      policy.summerMax <= policy.annualMax,
  );
export type TermPolicy = z.infer<typeof termPolicySchema>;
