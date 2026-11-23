import { expect, it } from "vitest";
import {
  hasUnparsedRequirement,
  meetingConflict,
  normalizeCatalog,
  normalizeMeeting,
  parseRequirement,
  prerequisiteCoverage,
} from "./index.ts";

const meeting = (dates: string, time = "Mo 12:00PM - 1:15PM") => ({
  dates,
  time,
  location: "Room A",
  instructor: "Example Instructor",
});
const seats = {
  capacity: "40",
  enrolled: "41",
  waitlist_capacity: "10",
  waitlist_total: "2",
  available_seats: "0",
  status: "Wait List",
};
function file(version = 3) {
  return {
    metadata: {
      schema_version: version,
      subject: "CSCI",
      subject_title: "Computer Science",
      total_courses: 1,
    },
    courses: [
      {
        subject: "CSCI",
        course_code: "3000A",
        title: "Example course",
        credits: "1.50 - 3.00",
        enrollment_requirement: "Prerequisite: CSCI1000",
        terms: [
          {
            term_code: "2420",
            term_name: "2026-27 Term 1",
            schedule: [
              {
                section: "AA-LEC (5210)",
                meetings: [meeting("7/9, 21/9")],
                availability: seats,
                enrollment_requirement: "Prerequisite: CSCI1000",
              },
              {
                section: "AAT01-TUT (5211)",
                meetings: [],
                availability: seats,
                enrollment_requirement: "Prerequisite: CSCI1000. Department consent needed.",
              },
              {
                section: "BT01-TUT (5212)",
                meetings: [],
                availability: seats,
                enrollment_requirement: "Department consent needed.",
              },
              {
                section: "--LEC (5213)",
                meetings: [],
                availability: seats,
                enrollment_requirement: "-",
              },
              { section: "-L01-LAB (5214)", meetings: [], availability: seats },
            ],
          },
        ],
      },
    ],
  };
}

it("rejects mismatched files and versions outside the pinned wire format", () => {
  expect(() => normalizeCatalog(file(1))).toThrow();
  expect(() => normalizeCatalog(file(4))).toThrow();
  const badCount = file();
  badCount.metadata.total_courses = 2;
  expect(() => normalizeCatalog(badCount)).toThrow(/count/);
  const badSubject = file();
  badSubject.courses[0]!.subject = "MATH";
  expect(() => normalizeCatalog(badSubject)).toThrow(/subject/);
});

it("normalizes ranges and seats and pairs only identifiable components", () => {
  const course = normalizeCatalog(file()).courses[0]!;
  expect(course.code).toBe("CSCI3000A");
  expect(course.units).toEqual({ min: 1.5, max: 3 });
  const sections = course.offerings[0]!.sections;
  expect(
    sections.map(({ cohort, component, classNumber, pairing }) => [
      cohort,
      component,
      classNumber,
      pairing,
    ]),
  ).toEqual([
    ["AA", "LEC", "5210", "known"],
    ["AA", "TUT", "5211", "known"],
    [null, "TUT", "5212", "manual"],
    ["-", "LEC", "5213", "known"],
    ["-", "LAB", "5214", "known"],
  ]);
  expect(sections[0]!.availability).toMatchObject({
    capacity: 40,
    enrolled: 41,
    availableSeats: 0,
    status: "Wait List",
  });
});

it("compares exact weeks and half-open time intervals", () => {
  const a = normalizeMeeting(meeting("21/9, 7/9, 21/9, 11/1"), 2026);
  expect(a).toMatchObject({
    kind: "scheduled",
    weekday: 1,
    startMinute: 720,
    endMinute: 795,
    dates: ["2026-09-07", "2026-09-21", "2027-01-11"],
  });
  expect(meetingConflict(a, normalizeMeeting(meeting("14/9"), 2026))).toBe("clear");
  expect(meetingConflict(a, normalizeMeeting(meeting("21/9", "Mo 1:15PM - 2:00PM"), 2026))).toBe(
    "clear",
  );
  expect(meetingConflict(a, normalizeMeeting(meeting("21/9", "Mo 1:00PM - 2:00PM"), 2026))).toBe(
    "conflict",
  );
  const tba = normalizeMeeting(meeting("07/09/2026 - 30/11/2026", "TBA"), 2026);
  expect(tba).toMatchObject({ kind: "manual", reason: "unscheduled" });
  expect(meetingConflict(a, tba)).toBe("check manually");
  expect(normalizeMeeting(meeting("31/9"), 2026)).toMatchObject({
    kind: "manual",
    reason: "invalid-dates",
  });
  expect(normalizeMeeting(meeting("27/9"), 2026)).toMatchObject({
    kind: "manual",
    reason: "invalid-dates",
  });
});

it("preserves grouped logic, explicit alternatives, exclusions and programme restrictions", () => {
  const rule = parseRequirement(
    "Prerequisite: (ENGG1110/ESTR1002 or MATH1510) AND (CSCI1010 or 1020).\n" +
      "Not for students who have taken CSCI2100 or 2520.\nFor students in Computer Science or Computer Engineering.",
  );
  const course = (code: string) => ({ kind: "course", code });
  expect(rule).toEqual({
    kind: "and",
    children: [
      {
        kind: "prerequisite",
        rule: {
          kind: "and",
          children: [
            {
              kind: "or",
              children: [
                { kind: "equivalent", codes: ["ENGG1110", "ESTR1002"] },
                course("MATH1510"),
              ],
            },
            { kind: "or", children: [course("CSCI1010"), course("CSCI1020")] },
          ],
        },
      },
      {
        kind: "exclusion",
        rule: { kind: "or", children: [course("CSCI2100"), course("CSCI2520")] },
      },
      {
        kind: "or",
        children: [
          { kind: "programme", allowed: true, name: "Computer Science" },
          { kind: "programme", allowed: true, name: "Computer Engineering" },
        ],
      },
    ],
  });
  expect(parseRequirement("Pre-requisite/Co-requisite: CSCI1010")?.kind).toBe(
    "prerequisiteOrCorequisite",
  );
  expect(parseRequirement("For PGDE students only")).toEqual({
    kind: "programme",
    allowed: true,
    name: "PGDE",
  });
  expect(parseRequirement("Not for students in Computer Science")).toEqual({
    kind: "programme",
    allowed: false,
    name: "Computer Science",
  });
});

it.each([
  "Prerequisite: Grade B or above in CSCI1010",
  "Prerequisite: CSCI1010 and CSCI1020 or MATH1510",
  "Prerequisite: CSCI1010 and CSCI1020, MATH1510",
  "Prerequisite: 1020",
  "Prerequisite: (MATH1000 or 1001) or 1002",
  "Not for students who have taken MATH1000 and 1001",
  "For students in Computer Science who have department approval",
  "For female students only",
])("keeps an ambiguous clause intact for manual review: %s", (text) => {
  expect(parseRequirement(text)).toEqual({ kind: "unparsed", text, status: "check manually" });
});

it("counts distinct requirements once and keeps unverified equivalents visible", () => {
  const rule = parseRequirement("Prerequisite: CSCI1000 or equivalent")!;
  expect(hasUnparsedRequirement(rule)).toBe(true);
  expect(prerequisiteCoverage([normalizeCatalog(file())])).toEqual([
    { subject: "CSCI", total: 3, parsed: 1, partial: 1, unparsed: 1 },
  ]);
});
