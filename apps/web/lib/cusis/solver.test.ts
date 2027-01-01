import { describe, expect, it } from "vitest";
import {
  auditDegree,
  buildTimetableIcs,
  checkPrerequisites,
  parsePromptConstraints,
  planTwoTermSequence,
  solveTimetables,
} from "./solver";

describe("AutoCUSIS deterministic pilot solver", () => {
  it("enforces prerequisites for CSCI3100 and clears once CSCI2100 is completed", () => {
    expect(checkPrerequisites("CSCI3100", new Set(["ENGG1110"]))).toMatchObject({
      ok: false,
      missing: ["CSCI2100"],
    });
    expect(checkPrerequisites("CSCI3100", new Set(["CSCI2100"]))).toMatchObject({
      ok: true,
      missing: [],
    });

    const blocked = solveTimetables(
      ["CSCI3100", "STAT2001"],
      ["ENGG1110"],
      { blockFridayMorning: true, noEarlyMorning: false, blockWednesdayAfternoon: false, maxUnits: 18 },
    );
    expect(blocked.blockedByPrereq).toEqual([{ code: "CSCI3100", missing: ["CSCI2100"] }]);
    expect(blocked.solutions[0].items.map((i) => i.code)).toEqual(["STAT2001"]);
  });

  it("produces clash-free timetables respecting Friday morning blocks", () => {
    const solved = solveTimetables(
      ["CSCI3100", "STAT2001", "UGFH1000"],
      ["ENGG1110", "ENGG2440", "CSCI1130", "CSCI2100"],
      { blockFridayMorning: true, noEarlyMorning: false, blockWednesdayAfternoon: false, maxUnits: 18 },
      3,
    );

    expect(solved.blockedByPrereq).toEqual([]);
    expect(solved.solutions.length).toBeGreaterThanOrEqual(2);

    for (const sol of solved.solutions) {
      const meetings = sol.items.flatMap((i) => i.section.meetings);
      for (const m of meetings) {
        if (m.day === "FRI") expect(m.startMin).toBeGreaterThanOrEqual(750);
      }
      for (let i = 0; i < meetings.length; i++) {
        for (let j = i + 1; j < meetings.length; j++) {
          const sameDay = meetings[i].day === meetings[j].day;
          const overlap =
            sameDay &&
            meetings[i].startMin < meetings[j].endMin &&
            meetings[j].startMin < meetings[i].endMin;
          expect(overlap).toBe(false);
        }
      }
    }
  });

  it("reports explicit conflicts when hard constraints leave zero feasible sections", () => {
    const infeasible = solveTimetables(
      ["CSCI3250"],
      [],
      { blockFridayMorning: true, noEarlyMorning: false, blockWednesdayAfternoon: false, maxUnits: 18 },
    );
    expect(infeasible.solutions).toEqual([]);
    expect(infeasible.conflicts[0]).toContain("CSCI3250");
  });

  it("parses valid pilot course codes and flags unknown codes instead of inventing them", () => {
    const parsed = parsePromptConstraints(
      "Keep Friday morning free and prioritize CSCI3100 + STAT2001 + FAKE9999.",
      {
        targets: ["UGFH1000"],
        completed: ["CSCI2100"],
        constraints: {
          blockFridayMorning: false,
          noEarlyMorning: false,
          blockWednesdayAfternoon: false,
          maxUnits: 18,
        },
      },
    );
    expect(parsed.targets).toEqual(["CSCI3100", "STAT2001"]);
    expect(parsed.unknownCodes).toEqual(["FAKE9999"]);
    expect(parsed.constraints.blockFridayMorning).toBe(true);
  });

  it("computes degree audit units and generates valid ICS output", () => {
    const audit = auditDegree(["ENGG1110", "ENGG2440", "CSCI2100"], ["STAT2001", "CSCI3100", "UGFH1000"]);
    expect(audit).toEqual([
      { group: "foundation", completedUnits: 6, plannedUnits: 3, targetUnits: 9, remainingUnits: 0 },
      { group: "major_core", completedUnits: 3, plannedUnits: 3, targetUnits: 12, remainingUnits: 6 },
      { group: "university_core", completedUnits: 0, plannedUnits: 3, targetUnits: 6, remainingUnits: 3 },
    ]);

    const solved = solveTimetables(
      ["CSCI3100", "STAT2001"],
      ["CSCI2100"],
      { blockFridayMorning: true, noEarlyMorning: false, blockWednesdayAfternoon: false, maxUnits: 18 },
      1,
    );
    const ics = buildTimetableIcs(solved.solutions[0]);
    expect(ics).toContain("BEGIN:VCALENDAR");
    expect(ics).toContain("CSCI3100");
    expect(ics).toContain("END:VCALENDAR");
  });

  it("auto-sequences missing prerequisites into Term 1 and unlocks Term 2 targets", () => {
    const seq = planTwoTermSequence(
      ["CSCI3100", "STAT2001"],
      ["ENGG1110", "ENGG2440", "CSCI1130"],
      { blockFridayMorning: true, noEarlyMorning: false, blockWednesdayAfternoon: false, maxUnits: 18 },
    );
    expect(seq.autoPrereqs).toEqual(["CSCI2100"]);
    expect(seq.term1.solutions[0].items.map((i) => i.code)).toContain("CSCI2100");
    expect(seq.term1.solutions[0].items.map((i) => i.code)).toContain("STAT2001");
    expect(seq.term2.solutions[0].items.map((i) => i.code)).toEqual(["CSCI3100"]);
  });
});
