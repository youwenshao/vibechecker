import {
  PILOT_CATALOG,
  PILOT_REQUIREMENTS,
  type CatalogCourse,
  type CourseSection,
  type Meeting,
  type RequirementGroup,
} from "./catalog";

function indexCatalog(catalog: CatalogCourse[]) {
  return new Map(catalog.map((c) => [c.code, c]));
}

export type HardConstraints = {
  blockFridayMorning: boolean;
  noEarlyMorning: boolean;
  blockWednesdayAfternoon: boolean;
  maxUnits: number;
};

export type PlacedCourse = {
  code: string;
  title: string;
  units: number;
  section: CourseSection;
};

export type SolvedTimetable = {
  id: string;
  items: PlacedCourse[];
  totalUnits: number;
};

export type PrereqGap = {
  code: string;
  missing: string[];
};

export type SolveResult = {
  solutions: SolvedTimetable[];
  blockedByPrereq: PrereqGap[];
  conflicts: string[];
  evaluated: number;
  totalUnits: number;
};

export function checkPrerequisites(
  code: string,
  completedSet: Set<string>,
  catalog: CatalogCourse[] = PILOT_CATALOG,
): { ok: boolean; missing: string[]; rawMissingCodes: string[] } {
  const course = indexCatalog(catalog).get(code);
  if (!course?.prereqs) return { ok: true, missing: [], rawMissingCodes: [] };
  const { type, courses } = course.prereqs;
  if (type === "allOf") {
    const missing = courses.filter((req) => !completedSet.has(req));
    return { ok: missing.length === 0, missing, rawMissingCodes: missing };
  }
  const satisfied = courses.some((req) => completedSet.has(req));
  return {
    ok: satisfied,
    missing: satisfied ? [] : [courses.join(" or ")],
    rawMissingCodes: satisfied ? [] : [courses[0]].filter(Boolean),
  };
}

function meetingsOverlap(a: Meeting, b: Meeting): boolean {
  return a.day === b.day && a.startMin < b.endMin && b.startMin < a.endMin;
}

function violatesConstraints(meeting: Meeting, c: HardConstraints): boolean {
  if (c.blockFridayMorning && meeting.day === "FRI" && meeting.startMin < 750) return true;
  if (c.noEarlyMorning && meeting.startMin < 600) return true;
  if (c.blockWednesdayAfternoon && meeting.day === "WED" && meeting.endMin > 780) return true;
  return false;
}

function sectionValid(
  section: CourseSection,
  placed: PlacedCourse[],
  constraints: HardConstraints,
): boolean {
  for (const m of section.meetings) {
    if (violatesConstraints(m, constraints)) return false;
    for (const existing of placed) {
      for (const em of existing.section.meetings) {
        if (meetingsOverlap(m, em)) return false;
      }
    }
  }
  return true;
}

export function solveTimetables(
  targetCodes: string[],
  completed: string[],
  constraints: HardConstraints,
  limit = 3,
  catalog: CatalogCourse[] = PILOT_CATALOG,
): SolveResult {
  const byCode = indexCatalog(catalog);
  const completedSet = new Set(completed);
  const blockedByPrereq: PrereqGap[] = [];
  const eligible: CatalogCourse[] = [];
  const seen = new Set<string>();

  for (const rawCode of targetCodes) {
    const code = rawCode.trim().toUpperCase();
    if (seen.has(code) || completedSet.has(code)) continue;
    seen.add(code);
    const course = byCode.get(code);
    if (!course) continue;
    const prereq = checkPrerequisites(code, completedSet, catalog);
    if (!prereq.ok) {
      blockedByPrereq.push({ code, missing: prereq.missing });
    } else {
      eligible.push(course);
    }
  }

  const totalUnits = eligible.reduce((sum, c) => sum + c.units, 0);
  const conflicts: string[] = [];

  if (totalUnits > constraints.maxUnits) {
    conflicts.push(`Total eligible units (${totalUnits}) exceed limit (${constraints.maxUnits}).`);
    return { solutions: [], blockedByPrereq, conflicts, evaluated: 0, totalUnits };
  }

  if (!eligible.length) {
    return { solutions: [], blockedByPrereq, conflicts, evaluated: 0, totalUnits: 0 };
  }

  // Order most constrained courses (fewest feasible sections under constraints) first.
  const ranked = eligible
    .map((course) => ({
      course,
      allowed: course.sections.filter((sec) => sectionValid(sec, [], constraints)),
    }))
    .sort((a, b) => a.allowed.length - b.allowed.length);

  for (const item of ranked) {
    if (item.allowed.length === 0) {
      conflicts.push(`${item.course.code} has no sections matching active time constraints.`);
    }
  }
  if (conflicts.length) {
    return { solutions: [], blockedByPrereq, conflicts, evaluated: ranked.length, totalUnits };
  }

  const solutions: SolvedTimetable[] = [];
  const chosen: PlacedCourse[] = [];
  let evaluated = 0;

  function backtrack(idx: number) {
    if (solutions.length >= limit) return;
    if (idx === ranked.length) {
      solutions.push({
        id: chosen.map((c) => `${c.code}-${c.section.section}`).join("+"),
        items: [...chosen],
        totalUnits,
      });
      return;
    }
    const { course, allowed } = ranked[idx];
    for (const sec of allowed) {
      evaluated += 1;
      if (!sectionValid(sec, chosen, constraints)) continue;
      chosen.push({ code: course.code, title: course.title, units: course.units, section: sec });
      backtrack(idx + 1);
      chosen.pop();
      if (solutions.length >= limit) return;
    }
  }

  backtrack(0);

  if (!solutions.length && !conflicts.length) {
    conflicts.push("All remaining section combinations clash under active time constraints.");
  }

  return { solutions, blockedByPrereq, conflicts, evaluated, totalUnits };
}

export function parsePromptConstraints(
  prompt: string,
  fallback: { targets: string[]; completed: string[]; constraints: HardConstraints },
  catalog: CatalogCourse[] = PILOT_CATALOG,
): {
  targets: string[];
  completed: string[];
  constraints: HardConstraints;
  unknownCodes: string[];
} {
  const byCode = indexCatalog(catalog);
  const normalized = prompt.trim();
  if (!normalized) {
    return { ...fallback, unknownCodes: [] };
  }
  const mentioned = [...new Set(normalized.toUpperCase().match(/\b[A-Z]{4}\d{4}\b/g) ?? [])];
  const validMentioned = mentioned.filter((code) => byCode.has(code));
  const unknownCodes = mentioned.filter((code) => !byCode.has(code));

  const completedSet = new Set(fallback.completed);
  const targets = validMentioned.length
    ? validMentioned.filter((code) => !completedSet.has(code))
    : fallback.targets;

  const lower = normalized.toLowerCase();
  const blockFridayMorning =
    /friday\s*morning|fri\s*am|星期五上?早|週五早/.test(lower) || fallback.constraints.blockFridayMorning;
  const noEarlyMorning =
    /8:30|early\s*morning|no\s*morning|唔想上早堂|走早堂/.test(lower) || fallback.constraints.noEarlyMorning;
  const blockWednesdayAfternoon =
    /wednesday\s*afternoon|wed\s*pm|星期三下午|週三下午/.test(lower) ||
    fallback.constraints.blockWednesdayAfternoon;

  return {
    targets: targets.length ? targets : fallback.targets,
    completed: fallback.completed,
    constraints: {
      ...fallback.constraints,
      blockFridayMorning,
      noEarlyMorning,
      blockWednesdayAfternoon,
    },
    unknownCodes,
  };
}

export type AuditRow = {
  group: RequirementGroup;
  completedUnits: number;
  plannedUnits: number;
  targetUnits: number;
  remainingUnits: number;
};

export function auditDegree(
  completed: string[],
  planned: string[],
  catalog: CatalogCourse[] = PILOT_CATALOG,
): AuditRow[] {
  const byCode = indexCatalog(catalog);
  const completedSet = new Set(completed);
  const plannedSet = new Set(planned);

  return PILOT_REQUIREMENTS.map(({ group, targetUnits }) => {
    let completedUnits = 0;
    let plannedUnits = 0;
    for (const code of completedSet) {
      const c = byCode.get(code);
      if (c && c.category === group) completedUnits += c.units;
    }
    for (const code of plannedSet) {
      if (completedSet.has(code)) continue;
      const c = byCode.get(code);
      if (c && c.category === group) plannedUnits += c.units;
    }
    return {
      group,
      completedUnits,
      plannedUnits,
      targetUnits,
      remainingUnits: Math.max(0, targetUnits - completedUnits - plannedUnits),
    };
  });
}

export type TwoTermPlan = {
  term1: SolveResult;
  term2: SolveResult;
  autoPrereqs: string[];
};

export function planTwoTermSequence(
  targetCodes: string[],
  completed: string[],
  constraints: HardConstraints,
  catalog: CatalogCourse[] = PILOT_CATALOG,
): TwoTermPlan {
  const byCode = indexCatalog(catalog);
  const completedSet = new Set(completed);
  const term1List: string[] = [];
  const term2List: string[] = [];
  const autoPrereqs: string[] = [];

  for (const raw of targetCodes) {
    const code = raw.trim().toUpperCase();
    if (!byCode.has(code) || completedSet.has(code)) continue;
    const prereq = checkPrerequisites(code, completedSet, catalog);
    if (prereq.ok) {
      if (!term1List.includes(code)) term1List.push(code);
    } else {
      for (const miss of prereq.rawMissingCodes) {
        if (byCode.has(miss) && !completedSet.has(miss)) {
          if (!term1List.includes(miss)) term1List.unshift(miss);
          if (!autoPrereqs.includes(miss)) autoPrereqs.push(miss);
        }
      }
      if (!term2List.includes(code)) term2List.push(code);
    }
  }

  const term1 = solveTimetables(term1List, completed, constraints, 1, catalog);
  const placedT1 = term1.solutions[0]?.items.map((i) => i.code) ?? [];
  const afterT1Completed = [...completed, ...placedT1];
  const term2 = solveTimetables(term2List, afterT1Completed, constraints, 1, catalog);

  return { term1, term2, autoPrereqs };
}

const ICS_BYDAY: Record<string, string> = {
  MON: "MO",
  TUE: "TU",
  WED: "WE",
  THU: "TH",
  FRI: "FR",
};

const ICS_SEED_DAY: Record<string, string> = {
  MON: "20260112",
  TUE: "20260113",
  WED: "20260114",
  THU: "20260115",
  FRI: "20260116",
};

function hhmmss(min: number): string {
  const h = String(Math.floor(min / 60)).padStart(2, "0");
  const m = String(min % 60).padStart(2, "0");
  return `${h}${m}00`;
}

export function buildTimetableIcs(solution: SolvedTimetable): string {
  const lines = [
    "BEGIN:VCALENDAR",
    "VERSION:2.0",
    "PRODID:-//VibeChecker//AutoCUSIS Pilot//EN",
  ];
  for (const item of solution.items) {
    for (const mtg of item.section.meetings) {
      const day = ICS_SEED_DAY[mtg.day] ?? "20260112";
      lines.push(
        "BEGIN:VEVENT",
        `UID:${item.code}-${item.section.section}-${mtg.day}-${mtg.startMin}@vibechecker.io`,
        `SUMMARY:${item.code} (${item.section.section}) - ${item.title}`,
        `LOCATION:${mtg.room}`,
        `DTSTART;TZID=Asia/Hong_Kong:${day}T${hhmmss(mtg.startMin)}`,
        `DTEND;TZID=Asia/Hong_Kong:${day}T${hhmmss(mtg.endMin)}`,
        `RRULE:FREQ=WEEKLY;BYDAY=${ICS_BYDAY[mtg.day]};COUNT=13`,
        "END:VEVENT",
      );
    }
  }
  lines.push("END:VCALENDAR");
  return lines.join("\r\n");
}
