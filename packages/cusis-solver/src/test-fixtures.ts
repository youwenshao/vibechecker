import type { Course, Meeting, Offering, Requirement, Section } from "@vibechecker/cusis-catalog";
import type { Rule, TermPolicy } from "@vibechecker/cusis-requirements";

export const source = { url: "https://example.edu/study-scheme", page: 1 };
export const policy: TermPolicy = {
  schemaVersion: 1,
  revision: 1,
  intake: "2026-27",
  source,
  annualMax: 39,
  regularMin: 9,
  regularMax: 18,
  summerMax: 6,
  firstProbationMax: 12,
  extendedProbationMax: 9,
};
export const proof = (code: string): Requirement => ({ kind: "course", code });
export const prereq = (code: string): Requirement => ({ kind: "prerequisite", rule: proof(code) });
export function section(
  id: string,
  start: number,
  dates = ["2026-09-07"],
  extras: Partial<Section> = {},
): Section {
  const meeting: Meeting = {
    kind: "scheduled",
    weekday: 1,
    startMinute: start,
    endMinute: start + 50,
    dates,
    location: "Fixture room",
    instructor: "Fixture teacher",
    sourceTime: "",
    sourceDates: "",
  };
  return {
    classNumber: id,
    label: "A",
    cohort: "A",
    component: "LEC",
    pairing: "known",
    attributes: "",
    requirements: null,
    meetings: [meeting],
    availability: {
      capacity: 50,
      enrolled: 1,
      waitlistCapacity: 0,
      waitlistTotal: 0,
      availableSeats: 49,
      status: "Open",
    },
    ...extras,
  };
}
export function offering(
  term: string,
  sessions: Section[],
  year = 2026,
  session = "Term 1",
): Offering {
  return {
    termCode: term,
    termName: year + "-" + String((year + 1) % 100).padStart(2, "0") + " " + session,
    academicYear: year,
    sections: sessions,
  };
}
export function course(code: string, offerings: Offering[], rule?: Requirement, units = 3): Course {
  return {
    code,
    subject: code.replace(/\d.*$/, ""),
    title: code,
    description: "",
    academicCareer: "Undergraduate",
    units: { min: units, max: units },
    offerings,
    requirements: rule ? { source: "Fixture", rule } : null,
  };
}
export function studyRule(id: string, details: Pick<Rule, "kind"> & Record<string, unknown>): Rule {
  return {
    id,
    title: id,
    source,
    verifiedBy: "Fixture reviewer",
    verifiedAt: "2026-11-24",
    ...details,
  } as Rule;
}
