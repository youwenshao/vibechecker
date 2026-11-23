import type { Course, Offering, Requirement } from "@vibechecker/cusis-catalog";
import {
  courseCode,
  matchesUnitRule,
  type RequirementSet,
  type Rule,
  type TermPolicy,
  unitHundredths,
  visitRules,
} from "@vibechecker/cusis-requirements";
import { type AuditItem, auditProgress, type CourseCredit } from "./audit.ts";
import { dependencyCodes, type EnrollmentContext, enrollmentStatus } from "./eligibility.ts";
import { type HardConstraint, type Preferences, solveTerm, type Timetable } from "./timetable.ts";

export type Session = "term1" | "term2" | "summer";
export type PlanningTerm = {
  code: string;
  academicYear: number;
  session: Session;
  availability: "published" | "future";
  committedUnits?: number;
  probation?: "first" | "extended";
  constraints?: readonly HardConstraint[];
};
export type DegreeInput = {
  catalog: readonly Course[];
  history?: readonly { courses: readonly Course[] }[];
  terms: readonly PlanningTerm[];
  requirements: readonly RequirementSet[];
  policy: TermPolicy;
  completed: readonly CourseCredit[];
  requiredCourses?: readonly string[];
  electivePool?: readonly string[];
  earlierLoad?: Readonly<Record<number, number>>;
  programmeNames?: readonly string[];
  preferences?: Preferences;
  searchLimit?: number;
};
export type PlannedCourse = CourseCredit & {
  termCode: string;
  offering: "published" | "estimated";
  estimatedFrom?: string;
};
export type PlannedTerm = {
  term: PlanningTerm;
  units: number;
  maxUnits: number;
  belowMinimum: boolean;
  courses: PlannedCourse[];
  timetable?: Timetable;
};
type Unscheduled = {
  code: string;
  reason:
    | "unknown-course"
    | "no-offering"
    | "manual-review"
    | "ineligible-or-conflict"
    | "search-limit";
};
export type DegreePlan = {
  status: "complete" | "partial";
  terms: PlannedTerm[];
  unscheduled: Unscheduled[];
  audit: ReturnType<typeof auditProgress>;
  policySource: TermPolicy["source"];
  searchComplete: boolean;
};
type Available = { offering: Offering; estimated: boolean };
type Demand = { code: string; priority: number };
const termOrder = { term1: 0, term2: 1, summer: 2 };
const sequence = (year: number, session: Session) => year * 3 + termOrder[session];

function sessionOf(offering: Offering): Session | undefined {
  return offering.termName.endsWith(" Term 1")
    ? "term1"
    : offering.termName.endsWith(" Term 2")
      ? "term2"
      : offering.termName.endsWith(" Summer Session")
        ? "summer"
        : undefined;
}

function indexedOfferings(input: DegreeInput) {
  const history = new Map<string, Offering[]>();
  for (const snapshot of [...(input.history ?? []), { courses: input.catalog }]) {
    for (const course of snapshot.courses) {
      const distinct = new Map(
        (history.get(course.code) ?? []).map((offering) => [offering.termCode, offering]),
      );
      for (const offering of course.offerings) {
        if (offering.sections.length > 0) distinct.set(offering.termCode, offering);
      }
      history.set(
        course.code,
        [...distinct.values()].sort(
          (a, b) => b.academicYear - a.academicYear || b.termCode.localeCompare(a.termCode, "en"),
        ),
      );
    }
  }
  return history;
}

function availableIn(
  course: Course,
  term: PlanningTerm,
  history: ReadonlyMap<string, Offering[]>,
): Available | undefined {
  const published = course.offerings.find(
    (item) =>
      item.termCode === term.code &&
      item.sections.length > 0 &&
      item.academicYear === term.academicYear &&
      sessionOf(item) === term.session,
  );
  if (published) return { offering: published, estimated: false };
  if (term.availability !== "future") return;
  const previous = history
    .get(course.code)
    ?.find((item) => item.academicYear < term.academicYear && sessionOf(item) === term.session);
  if (previous) return { offering: previous, estimated: true };
}

function sectionRules(offering: Offering): Requirement[] {
  return offering.sections.flatMap((section) =>
    section.requirements ? [section.requirements.rule] : [],
  );
}

function canSelectSections(offering: Offering, context: EnrollmentContext) {
  const eligible = offering.sections.filter(
    (section) =>
      section.pairing === "known" &&
      (!section.requirements ||
        enrollmentStatus(section.requirements.rule, context) === "eligible"),
  );
  const components = new Set(offering.sections.map((section) => section.component));
  if (components.size === 1) return eligible.length > 0;
  const cohorts = new Map<string, Set<string>>();
  for (const section of eligible) {
    if (section.cohort === null) continue;
    const byCohort = cohorts.get(section.cohort) ?? new Set<string>();
    byCohort.add(section.component);
    if (byCohort.size === components.size) return true;
    cohorts.set(section.cohort, byCohort);
  }
  return false;
}

function unmetLeaves(items: readonly AuditItem[]): Set<string> {
  const missed = new Set<string>();
  function collect(item: AuditItem) {
    if (item.status === "satisfied") return;
    if (!item.children.length) missed.add(item.id);
    for (const child of item.children) collect(child);
  }
  for (const item of items) collect(item);
  return missed;
}

function demandRules(input: DegreeInput) {
  const result = new Map<string, Demand[]>();
  const programmes = new Set(input.requirements.map((set) => set.id));
  const candidateCodes = input.catalog.map((course) => course.code).sort();
  for (const set of input.requirements) {
    for (const root of [set.requirements, ...(set.overlays ?? [])]) {
      visitRules(root, (rule: Rule) => {
        const overlay = root !== set.requirements;
        if (rule.kind === "course") result.set(rule.id, [{ code: rule.code, priority: 70 }]);
        if (rule.kind === "equivalent")
          result.set(
            rule.id,
            rule.codes.map((code) => ({ code, priority: 66 })),
          );
        if (rule.kind === "chooseUnits") {
          const codes = rule.from.all ? (input.electivePool ?? []) : candidateCodes;
          result.set(
            rule.id,
            codes
              .filter((code) => matchesUnitRule(code, rule, programmes))
              .map((code) => ({
                code,
                priority: overlay ? 4 : 25,
              })),
          );
        }
      });
    }
  }
  return result;
}

function termCeiling(term: PlanningTerm, policy: TermPolicy) {
  if (term.session === "summer") return policy.summerMax;
  if (term.probation === "first") return policy.firstProbationMax;
  if (term.probation === "extended") return policy.extendedProbationMax;
  return policy.regularMax;
}

export function planDegree(input: DegreeInput): DegreePlan {
  const terms = [...input.terms].sort(
    (a, b) => sequence(a.academicYear, a.session) - sequence(b.academicYear, b.session),
  );
  if (
    terms.some(
      (term, index) =>
        !Number.isInteger(term.academicYear) ||
        term.academicYear < 2000 ||
        (index > 0 &&
          sequence(term.academicYear, term.session) ===
            sequence(terms[index - 1]!.academicYear, terms[index - 1]!.session)),
    ) ||
    new Set(terms.map((term) => term.code)).size !== terms.length
  )
    throw new Error("Duplicate or invalid planning term");
  if (input.requirements.some((set) => set.intake !== input.policy.intake))
    throw new Error("Term policy intake differs from requirements");
  const limit = input.searchLimit ?? 12_000;
  if (!Number.isSafeInteger(limit) || limit < 1) throw new Error("Invalid degree search limit");
  const annualLimit = unitHundredths(input.policy.annualMax);
  const yearLoads = new Map(
    Object.entries(input.earlierLoad ?? {}).map(([year, units]) => [
      Number(year),
      unitHundredths(units),
    ]),
  );
  for (const term of terms) {
    const committed = unitHundredths(term.committedUnits ?? 0);
    if (committed > unitHundredths(termCeiling(term, input.policy)))
      throw new Error("Committed units exceed the term limit");
    yearLoads.set(term.academicYear, (yearLoads.get(term.academicYear) ?? 0) + committed);
  }
  if ([...yearLoads.values()].some((amount) => amount > annualLimit))
    throw new Error("Committed units exceed the academic-year limit");

  const catalog = new Map(input.catalog.map((course) => [course.code, course]));
  const history = indexedOfferings(input);
  const available = terms.map(
    (term) =>
      new Map(
        input.catalog.flatMap((course) => {
          const match = availableIn(course, term, history);
          return match ? [[course.code, match] as const] : [];
        }),
      ),
  );
  const requests = [
    ...new Set((input.requiredCourses ?? []).map((code) => courseCode.parse(code))),
  ].sort();
  const targetRules = demandRules(input);
  const prior = new Set(input.completed.map((credit) => credit.code));
  const chosen: PlannedCourse[] = [];
  const plannedTerms: PlannedTerm[] = [];
  const manual = new Set<string>();
  const programmeNames =
    input.programmeNames ?? input.requirements.flatMap((set) => set.programmeNames ?? []);
  let steps = 0;
  let searchComplete = true;
  function spend() {
    if (++steps <= limit) return true;
    searchComplete = false;
    return false;
  }
  const audit = (credits: readonly CourseCredit[], planning = false) =>
    auditProgress({
      requirements: input.requirements,
      completed: planning ? [...input.completed, ...credits] : input.completed,
      planned: planning ? [] : credits,
    });

  for (const [index, term] of terms.entries()) {
    const options = available[index]!;
    const maximum = unitHundredths(termCeiling(term, input.policy));
    const committed = unitHundredths(term.committedUnits ?? 0);
    const allowable = Math.min(
      maximum - committed,
      annualLimit - (yearLoads.get(term.academicYear) ?? 0),
    );
    let selected = new Set<string>();
    let timetable: Timetable | undefined;
    const amounts = new Map(
      [...options.keys()].map((code) => [code, unitHundredths(catalog.get(code)!.units.min)]),
    );
    const total = (codes: ReadonlySet<string>) =>
      [...codes].reduce((sum, code) => sum + amounts.get(code)!, 0);
    const creditFor = (code: string): PlannedCourse => {
      const observed = options.get(code)!;
      return {
        code,
        units: amounts.get(code)! / 100,
        termCode: term.code,
        offering: observed.estimated ? "estimated" : "published",
        ...(observed.estimated
          ? { estimated: true, estimatedFrom: observed.offering.termCode }
          : {}),
      };
    };
    const failed = new Set<string>();

    function tryBundle(
      codes: Set<string>,
      visited: Set<string>,
    ): { codes: Set<string>; timetable?: Timetable } | null {
      if (!spend() || total(codes) > allowable) return null;
      const key = [...codes].sort().join(",");
      if (visited.has(key)) return null;
      visited.add(key);
      const context = { completed: prior, concurrent: codes, programmeNames };
      let missing: string[] = [];
      for (const code of codes) {
        const course = catalog.get(code)!;
        const observation = options.get(code)!;
        const rule = course.requirements?.rule;
        const status = rule ? enrollmentStatus(rule, context) : "eligible";
        if (status === "manual") manual.add(code);
        if (status !== "eligible") {
          missing = rule ? dependencyCodes(rule, true) : [];
          if (!missing.length) return null;
          break;
        }
        if (!canSelectSections(observation.offering, context)) {
          const rules = sectionRules(observation.offering);
          if (
            rules.some((rule) => enrollmentStatus(rule, context) === "manual") ||
            observation.offering.sections.some((section) => section.pairing === "manual")
          )
            manual.add(code);
          missing = rules.flatMap((rule) => dependencyCodes(rule, true));
          if (!missing.length) return null;
          break;
        }
      }
      if (missing.length) {
        for (const code of [...new Set(missing)].sort()) {
          if (codes.has(code) || prior.has(code) || !options.has(code)) continue;
          const result = tryBundle(new Set([...codes, code]), visited);
          if (result) return result;
        }
        return null;
      }
      if (
        term.availability === "future" &&
        [...codes].some((code) => options.get(code)!.estimated)
      ) {
        // Preserve a checked timetable for any assignments whose sections are already published.
        const published = [...codes].filter((code) => !options.get(code)!.estimated);
        if (!published.length) return { codes };
        // An estimated co-requisite cannot verify the enrollment of a published section.
        const result = solveTerm({
          catalog: published.map((code) => catalog.get(code)!),
          termCode: term.code,
          courses: published.map((code) => ({ code })),
          completed: [...prior],
          programmeNames,
          topK: 1,
          constraints: term.constraints,
          preferences: input.preferences,
        });
        if (result.status === "solved") return { codes, timetable: result.timetables[0]! };
        if (result.status === "manual-review") result.courses.forEach((code) => manual.add(code));
        if (result.status === "search-limit") searchComplete = false;
        return null;
      }
      const result = solveTerm({
        catalog: [...codes].map((code) => catalog.get(code)!),
        termCode: term.code,
        courses: [...codes].map((code) => ({ code })),
        completed: [...prior],
        programmeNames,
        topK: 1,
        constraints: term.constraints,
        preferences: input.preferences,
      });
      if (result.status === "solved") return { codes, timetable: result.timetables[0]! };
      if (result.status === "manual-review") result.courses.forEach((code) => manual.add(code));
      if (result.status === "search-limit") searchComplete = false;
      return null;
    }

    while (steps < limit && searchComplete) {
      const current = [...selected].map(creditFor);
      const goals = unmetLeaves(audit([...chosen, ...current], true).items);
      const demands = new Map<string, { priority: number; deadline: number }>();
      function need(code: string, priority: number, latest: number, seen: Set<string>) {
        if (prior.has(code) || selected.has(code) || seen.has(code)) return;
        let deadline = latest;
        while (deadline >= index && !available[deadline]!.has(code)) deadline--;
        if (deadline < index) return;
        const existing = demands.get(code);
        if (
          existing &&
          (existing.priority > priority ||
            (existing.priority === priority && existing.deadline <= deadline))
        )
          return;
        demands.set(code, { priority, deadline });
        const course = catalog.get(code);
        const offered = available
          .slice(index, deadline + 1)
          .find((entry) => entry.has(code))
          ?.get(code);
        const context = { completed: prior, concurrent: selected, programmeNames };
        const sourceRules = course?.requirements ? [course.requirements.rule] : [];
        const rules = sourceRules.concat(offered ? sectionRules(offered.offering) : []);
        for (const rule of rules) {
          if (enrollmentStatus(rule, context) === "eligible") continue;
          const simultaneous = new Set(dependencyCodes(rule, true));
          for (const dependency of new Set(dependencyCodes(rule))) {
            need(
              dependency,
              Math.max(1, priority - 1),
              deadline - (simultaneous.has(dependency) ? 0 : 1),
              new Set([...seen, code]),
            );
          }
        }
      }
      for (const code of requests) need(code, 100, terms.length - 1, new Set());
      for (const goal of goals) {
        for (const demand of targetRules.get(goal) ?? [])
          need(demand.code, demand.priority, terms.length - 1, new Set());
      }
      const ranked = [...demands]
        .filter(([code]) => options.has(code) && !failed.has(code))
        .map(([code, { priority, deadline }]) => ({
          code,
          priority,
          deadline,
          slots: available.slice(index, deadline + 1).filter((term) => term.has(code)).length,
        }))
        .sort(
          (a, b) =>
            Math.floor(b.priority / 30) - Math.floor(a.priority / 30) ||
            a.deadline - b.deadline ||
            b.priority - a.priority ||
            a.slots - b.slots ||
            a.code.localeCompare(b.code, "en"),
        );
      let progress = false;
      for (const candidate of ranked) {
        const result = tryBundle(new Set([...selected, candidate.code]), new Set());
        if (!searchComplete) break;
        if (!result) {
          failed.add(candidate.code);
          continue;
        }
        selected = result.codes;
        timetable = result.timetable;
        failed.clear();
        progress = true;
        break;
      }
      if (!progress) break;
    }
    const courses = [...selected].sort().map(creditFor);
    const newUnits = total(selected);
    yearLoads.set(term.academicYear, (yearLoads.get(term.academicYear) ?? 0) + newUnits);
    for (const course of courses) {
      prior.add(course.code);
      chosen.push(course);
    }
    if (courses.length || committed)
      plannedTerms.push({
        term,
        courses,
        timetable,
        units: (committed + newUnits) / 100,
        maxUnits: maximum / 100,
        belowMinimum:
          term.session !== "summer" &&
          committed + newUnits < unitHundredths(input.policy.regularMin),
      });
    if (steps >= limit) searchComplete = false;
    if (!searchComplete) break;
  }
  const unscheduled: Unscheduled[] = requests
    .filter((code) => !prior.has(code))
    .map((code) => ({
      code,
      reason: !catalog.has(code)
        ? "unknown-course"
        : !available.some((term) => term.has(code))
          ? "no-offering"
          : manual.has(code)
            ? "manual-review"
            : !searchComplete
              ? "search-limit"
              : "ineligible-or-conflict",
    }));
  const projected = audit(chosen, true);
  return {
    status:
      !unscheduled.length &&
      projected.status === "satisfied" &&
      searchComplete &&
      !plannedTerms.some((term) => term.belowMinimum)
        ? "complete"
        : "partial",
    terms: plannedTerms,
    unscheduled,
    audit: audit(chosen),
    policySource: input.policy.source,
    searchComplete: searchComplete && projected.searchComplete,
  };
}
