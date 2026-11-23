import type { Requirement } from "@vibechecker/cusis-catalog";

export type Eligibility = "eligible" | "ineligible" | "manual";
export type EnrollmentContext = {
  completed: ReadonlySet<string>;
  concurrent: ReadonlySet<string>;
  programmeNames?: readonly string[];
};

export function enrollmentStatus(
  rule: Requirement,
  context: EnrollmentContext,
  concurrent = false,
): Eligibility {
  const hasCourse = (code: string) =>
    context.completed.has(code) || (concurrent && context.concurrent.has(code));
  const verdict = (passes: boolean): Eligibility => (passes ? "eligible" : "ineligible");
  switch (rule.kind) {
    case "course":
      return verdict(hasCourse(rule.code));
    case "equivalent":
      return verdict(rule.codes.some(hasCourse));
    case "programme":
      if (!context.programmeNames?.length) return "manual";
      return verdict(
        context.programmeNames.some(
          (name) => name.trim().toLowerCase() === rule.name.trim().toLowerCase(),
        ) === rule.allowed,
      );
    case "unparsed":
      return "manual";
    case "prerequisite":
      return enrollmentStatus(rule.rule, context, false);
    case "corequisite":
    case "prerequisiteOrCorequisite":
      return enrollmentStatus(rule.rule, context, true);
    case "exclusion": {
      const excluded = enrollmentStatus(rule.rule, context, true);
      return excluded === "manual" ? "manual" : verdict(excluded === "ineligible");
    }
    case "and":
    case "or": {
      const decisive = rule.kind === "and" ? "ineligible" : "eligible";
      let manual = false;
      for (const child of rule.children) {
        const result = enrollmentStatus(child, context, concurrent);
        if (result === decisive) return decisive;
        manual ||= result === "manual";
      }
      return manual ? "manual" : verdict(rule.kind === "and");
    }
  }
}

// Only explicit positive references can justify adding a prerequisite to a plan.
export function dependencyCodes(
  rule: Requirement,
  concurrentOnly = false,
  concurrent = false,
): string[] {
  switch (rule.kind) {
    case "course":
      return !concurrentOnly || concurrent ? [rule.code] : [];
    case "equivalent":
      return !concurrentOnly || concurrent ? rule.codes : [];
    case "and":
    case "or":
      return rule.children.flatMap((child) => dependencyCodes(child, concurrentOnly, concurrent));
    case "prerequisite":
      return dependencyCodes(rule.rule, concurrentOnly, false);
    case "corequisite":
    case "prerequisiteOrCorequisite":
      return dependencyCodes(rule.rule, concurrentOnly, true);
    default:
      return [];
  }
}
