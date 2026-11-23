import {
  type Course,
  type Meeting,
  meetingConflict,
  type Section,
} from "@vibechecker/cusis-catalog";
import { courseCode, unitHundredths } from "@vibechecker/cusis-requirements";
import { type EnrollmentContext, enrollmentStatus } from "./eligibility.ts";

type Scheduled = Extract<Meeting, { kind: "scheduled" }>;
export type CourseRequest = { code: string; units?: number; classNumbers?: readonly string[] };
export type HardConstraint = { id: string } & (
  | { kind: "dayOff"; weekday: number }
  | {
      kind: "blocked";
      weekday: number;
      startMinute: number;
      endMinute: number;
      dates?: readonly string[];
    }
  | { kind: "maxDailyMinutes"; minutes: number }
  | { kind: "openSeats" }
);
export type Preferences = {
  dayWeight?: number;
  early?: { before: number; weight: number };
  late?: { after: number; weight: number };
};
export type TimetableCourse = { code: string; units: number; sections: Section[] };
export type Timetable = { courses: TimetableCourse[]; penalty: number };
export type Conflict = { kind: "course"; code: string } | { kind: "constraint"; id: string };
export type TermResult =
  | { status: "solved"; timetables: Timetable[]; searchComplete: boolean }
  | { status: "infeasible"; conflict: Conflict[] }
  | { status: "manual-review"; courses: string[] }
  | { status: "search-limit" };
export type TermInput = {
  catalog: readonly Course[];
  termCode: string;
  courses: readonly CourseRequest[];
  completed?: readonly string[];
  programmeNames?: readonly string[];
  constraints?: readonly HardConstraint[];
  preferences?: Preferences;
  topK?: number;
  searchLimit?: number;
};

type Candidate = {
  course: TimetableCourse;
  meetings: Scheduled[];
  daily: Map<string, number>;
  days: number;
  penalty: number;
  key: string;
};
type Domain = { code: string; options: Candidate[]; manual: boolean };
type Budget = { remaining: number; exhausted: boolean };

function spend(budget: Budget) {
  if (budget.remaining > 0) {
    budget.remaining--;
    return true;
  }
  budget.exhausted = true;
  return false;
}

function minutes(value: number, max = 1440) {
  if (!Number.isInteger(value) || value < 0 || value > max)
    throw new Error("Invalid timetable minutes");
  return value;
}

function costWeight(value = 0) {
  if (!Number.isFinite(value) || value < 0) throw new Error("Invalid timetable preference weight");
  return value;
}

function validateConstraints(constraints: readonly HardConstraint[]) {
  const ids = new Set<string>();
  for (const entry of constraints) {
    if (!entry.id || ids.has(entry.id)) throw new Error("Duplicate or empty timetable constraint");
    ids.add(entry.id);
    if (
      "weekday" in entry &&
      (!Number.isInteger(entry.weekday) || entry.weekday < 1 || entry.weekday > 7)
    ) {
      throw new Error("Invalid timetable weekday");
    }
    if (entry.kind === "blocked" && minutes(entry.startMinute) >= minutes(entry.endMinute)) {
      throw new Error("Invalid blocked interval");
    }
    if (entry.kind === "maxDailyMinutes") minutes(entry.minutes);
  }
}

function overlap(a: Scheduled, b: Scheduled) {
  return meetingConflict(a, b) === "conflict";
}

function makeCandidate(
  code: string,
  units: number,
  selected: Section[],
  preferences: Preferences,
): Candidate | null {
  const meetings = selected.flatMap((section) => section.meetings) as Scheduled[];
  if (
    meetings.some((meeting, index) =>
      meetings.slice(0, index).some((prior) => overlap(prior, meeting)),
    )
  )
    return null;
  const daily = new Map<string, number>();
  let days = 0;
  let penalty = 0;
  for (const meeting of meetings) {
    days |= 1 << meeting.weekday;
    if (preferences.early) {
      penalty +=
        Math.max(0, Math.min(meeting.endMinute, preferences.early.before) - meeting.startMinute) *
        preferences.early.weight;
    }
    if (preferences.late) {
      penalty +=
        Math.max(0, meeting.endMinute - Math.max(meeting.startMinute, preferences.late.after)) *
        preferences.late.weight;
    }
    const duration = meeting.endMinute - meeting.startMinute;
    for (const date of meeting.dates) daily.set(date, (daily.get(date) ?? 0) + duration);
  }
  return {
    course: { code, units, sections: [...selected] },
    meetings,
    daily,
    days,
    penalty,
    key: selected
      .map((section) => section.classNumber)
      .sort()
      .join(","),
  };
}

function buildDomain(
  course: Course | undefined,
  request: CourseRequest,
  termCode: string,
  context: EnrollmentContext,
  prefs: Preferences,
  budget: Budget,
): Domain {
  const domain: Domain = { code: request.code, options: [], manual: false };
  const offering = course?.offerings.find((entry) => entry.termCode === termCode);
  if (!course || !offering || !offering.sections.length || context.completed.has(request.code))
    return domain;
  const units = request.units ?? course.units.min;
  const amount = unitHundredths(units);
  if (amount < unitHundredths(course.units.min) || amount > unitHundredths(course.units.max)) {
    throw new Error("Requested units are outside the catalog range for " + course.code);
  }
  if (course.requirements) {
    const status = enrollmentStatus(course.requirements.rule, context);
    if (status !== "eligible") {
      domain.manual = status === "manual";
      return domain;
    }
  }
  const fixed = new Set(request.classNumbers ?? []);
  if (
    [...fixed].some(
      (number) => !offering.sections.some((section) => section.classNumber === number),
    )
  )
    return domain;
  const components = [...new Set(offering.sections.map((section) => section.component))].sort();
  const byComponent = components.map((component) => {
    const options = offering.sections.filter((section) => section.component === component);
    const locked = options.filter((section) => fixed.has(section.classNumber));
    if (locked.length > 1) return [];
    return (locked.length ? locked : options)
      .filter((section) => {
        const eligibility = section.requirements
          ? enrollmentStatus(section.requirements.rule, context)
          : "eligible";
        const manual =
          section.pairing === "manual" ||
          !section.meetings.length ||
          section.meetings.some((meeting) => meeting.kind === "manual" || !meeting.dates.length);
        domain.manual ||= eligibility === "manual" || (eligibility === "eligible" && manual);
        return eligibility === "eligible" && !manual;
      })
      .sort((a, b) => a.classNumber.localeCompare(b.classNumber, "en"));
  });

  function visit(index: number, sections: Section[]) {
    if (!spend(budget)) return;
    const choices = byComponent[index];
    if (!choices) {
      const option = makeCandidate(request.code, units, sections, prefs);
      if (option) domain.options.push(option);
      return;
    }
    for (const section of choices) {
      if (
        byComponent.length > 1 &&
        (section.cohort === null || sections.some((selected) => selected.cohort !== section.cohort))
      )
        continue;
      visit(index + 1, [...sections, section]);
      if (budget.exhausted) return;
    }
  }
  visit(0, []);
  const seen = new Set<string>();
  domain.options = domain.options
    .filter((option) => {
      if (seen.has(option.key)) return false;
      seen.add(option.key);
      return true;
    })
    .sort((a, b) => a.penalty - b.penalty || a.key.localeCompare(b.key, "en"));
  return domain;
}

function permits(option: Candidate, constraints: readonly HardConstraint[]) {
  return constraints.every((constraint) => {
    switch (constraint.kind) {
      case "openSeats":
        return option.course.sections.every(
          (section) =>
            section.availability.status === "Open" && section.availability.availableSeats > 0,
        );
      case "maxDailyMinutes":
        return [...option.daily.values()].every((duration) => duration <= constraint.minutes);
      case "dayOff":
        return (option.days & (1 << constraint.weekday)) === 0;
      case "blocked":
        return !option.meetings.some(
          (meeting) =>
            meeting.weekday === constraint.weekday &&
            meeting.startMinute < constraint.endMinute &&
            constraint.startMinute < meeting.endMinute &&
            (!constraint.dates || meeting.dates.some((date) => constraint.dates!.includes(date))),
        );
    }
  });
}

function bitCount(bits: number) {
  let count = 0;
  for (; bits; bits &= bits - 1) count++;
  return count;
}

function search(
  domains: readonly Domain[],
  constraints: readonly HardConstraint[],
  dayWeight: number,
  topK: number,
  budget: Budget,
  firstOnly = false,
) {
  const ordered = domains
    .map((domain) => ({
      code: domain.code,
      options: domain.options.filter((option) => permits(option, constraints)),
    }))
    .sort((a, b) => a.options.length - b.options.length || a.code.localeCompare(b.code, "en"));
  const results: Timetable[] = [];
  if (ordered.some((domain) => !domain.options.length)) return results;
  const maxDaily = Math.min(
    ...constraints.flatMap((rule) => (rule.kind === "maxDailyMinutes" ? [rule.minutes] : [])),
  );
  const options: Candidate[] = [];
  const daily = new Map<string, number>();

  function visit(index: number, days: number, cost: number) {
    if (!spend(budget)) return;
    if (results.length === topK && cost >= results.at(-1)!.penalty) return;
    const domain = ordered[index];
    if (!domain) {
      results.push({
        courses: options
          .map((option) => option.course)
          .sort((a, b) => a.code.localeCompare(b.code, "en")),
        penalty: cost,
      });
      results.sort((a, b) => a.penalty - b.penalty);
      if (results.length > topK) results.pop();
      return;
    }
    for (const candidate of domain.options) {
      if (!spend(budget)) return;
      if (
        options.some((other) =>
          candidate.meetings.some((meeting) =>
            other.meetings.some((prior) => overlap(meeting, prior)),
          ),
        )
      )
        continue;
      if ([...candidate.daily].some(([date, value]) => value + (daily.get(date) ?? 0) > maxDaily))
        continue;
      for (const [date, value] of candidate.daily) daily.set(date, value + (daily.get(date) ?? 0));
      options.push(candidate);
      visit(
        index + 1,
        days | candidate.days,
        cost + candidate.penalty + dayWeight * bitCount(candidate.days & ~days),
      );
      options.pop();
      for (const [date, value] of candidate.daily) daily.set(date, daily.get(date)! - value);
      if (budget.exhausted || (firstOnly && results.length > 0)) return;
    }
  }
  visit(0, 0, 0);
  return results;
}

export function solveTerm(input: TermInput): TermResult {
  const budget = { remaining: input.searchLimit ?? 120_000, exhausted: false };
  const topK = input.topK ?? 3;
  if (
    !Number.isSafeInteger(budget.remaining) ||
    budget.remaining < 1 ||
    !Number.isSafeInteger(topK) ||
    topK < 1 ||
    topK > 25
  )
    throw new Error("Invalid timetable search limits");
  const prefs = input.preferences ?? {};
  costWeight(prefs.dayWeight);
  if (prefs.early) {
    minutes(prefs.early.before);
    costWeight(prefs.early.weight);
  }
  if (prefs.late) {
    minutes(prefs.late.after);
    costWeight(prefs.late.weight);
  }
  const constraints = input.constraints ?? [];
  validateConstraints(constraints);
  const concurrent = new Set(input.courses.map((request) => courseCode.parse(request.code)));
  if (concurrent.size !== input.courses.length) throw new Error("Duplicate timetable course");
  const completed = new Set(input.completed);
  const catalog = new Map(
    input.catalog
      .filter((course) => concurrent.has(course.code))
      .map((course) => [course.code, course]),
  );
  const context = { completed, concurrent, programmeNames: input.programmeNames };
  const domains = [...input.courses]
    .sort((a, b) => a.code.localeCompare(b.code, "en"))
    .map((request) =>
      buildDomain(catalog.get(request.code), request, input.termCode, context, prefs, budget),
    );
  const timetables = budget.exhausted
    ? []
    : search(domains, constraints, prefs.dayWeight ?? 0, topK, budget);
  if (timetables.length) return { status: "solved", timetables, searchComplete: !budget.exhausted };
  if (budget.exhausted) return { status: "search-limit" };
  const manual = domains.filter((domain) => domain.manual).map((domain) => domain.code);
  if (manual.length) return { status: "manual-review", courses: manual };

  // Shrink the unsatisfiable subset over requested courses and user constraints.
  // Eligibility is evaluated against the original enrollment context throughout.
  let core: Conflict[] = [
    ...domains.map(({ code }): Conflict => ({ kind: "course", code })),
    ...constraints.map(({ id }): Conflict => ({ kind: "constraint", id })),
  ];
  for (const entry of core.slice()) {
    const remainder = core.filter((item) => item !== entry);
    const courses = new Set(
      remainder.flatMap((item) => (item.kind === "course" ? [item.code] : [])),
    );
    const ids = new Set(remainder.flatMap((item) => (item.kind === "constraint" ? [item.id] : [])));
    if (
      !search(
        domains.filter((domain) => courses.has(domain.code)),
        constraints.filter((rule) => ids.has(rule.id)),
        0,
        1,
        budget,
        true,
      ).length
    ) {
      core = remainder;
    }
    if (budget.exhausted) return { status: "search-limit" };
  }
  return { status: "infeasible", conflict: core };
}
