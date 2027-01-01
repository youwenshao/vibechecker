import { describe, expect, it } from "vitest";
import {
  evaluatePrereqNode,
  parseCatalogSnapshot,
  parseMeetingTime,
  parsePrerequisiteText,
  parseSectionLabel,
} from "./ingest";

describe("EagleZhen schema_version 3 ingest & prerequisite AST parser", () => {
  it("parses complex parenthesized AND/OR prerequisites accurately", () => {
    const ast = parsePrerequisiteText("Prerequisite: (CSCI2100 OR ESTR2102) AND ENGG2440.");
    expect(evaluatePrereqNode(ast, new Set(["CSCI2100", "ENGG2440"])).ok).toBe(true);
    expect(evaluatePrereqNode(ast, new Set(["ESTR2102", "ENGG2440"])).ok).toBe(true);

    const missing = evaluatePrereqNode(ast, new Set(["ENGG2440"]));
    expect(missing.ok).toBe(false);
    expect(missing.missing[0]).toContain("CSCI2100");
  });

  it("emits unparsed manualCheck nodes without guessing unrecognized prose", () => {
    const ast = parsePrerequisiteText("MATH2010 or permission of instructor");
    const evalMissing = evaluatePrereqNode(ast, new Set());
    expect(evalMissing.ok).toBe(false);
    expect(evalMissing.manualCheck).toEqual(["permission of instructor"]);

    const evalHasCourse = evaluatePrereqNode(ast, new Set(["MATH2010"]));
    expect(evalHasCourse.ok).toBe(true);
    expect(evalHasCourse.manualCheck).toEqual([]);
  });

  it("normalizes CUHK section labels and meeting time strings", () => {
    expect(parseSectionLabel("B-LEC (3102)")).toEqual({
      section: "B",
      component: "LEC",
      classNbr: "3102",
    });
    expect(parseMeetingTime("Mo/We 10:30AM - 12:15PM @ YIA LT2")).toEqual([
      { day: "MON", startMin: 630, endMin: 735, room: "YIA LT2" },
      { day: "WED", startMin: 630, endMin: 735, room: "YIA LT2" },
    ]);
  });

  it("rejects non-v3 catalog schemas and computes prerequisite parse coverage", () => {
    expect(() =>
      parseCatalogSnapshot({ schema_version: 2, courses: [] }),
    ).toThrow();

    const parsed = parseCatalogSnapshot({
      schema_version: 3,
      _scraped_at: "2026-12-01T00:00:00Z",
      courses: [
        {
          code: "CSCI3100",
          title: "Software Engineering",
          units: 3,
          category: "major_core",
          enrollment_requirement: "CSCI2100",
          sections: [
            {
              label: "A-LEC (3101)",
              instructor: "Prof. Lyu",
              meetings: [{ time: "Mo/We 10:30AM - 12:15PM @ YIA LT2" }],
            },
          ],
        },
        {
          code: "MATH2010",
          title: "Advanced Calculus I",
          units: 3,
          category: "foundation",
          enrollment_requirement: "MATH1010 or permission of instructor",
          sections: [
            {
              label: "A-LEC (7001)",
              instructor: "Dr. Leung",
              meetings: [{ time: "Tu/Th 12:30PM - 2:15PM @ SC L1" }],
            },
          ],
        },
      ],
    });

    expect(parsed.courses).toHaveLength(2);
    expect(parsed.coverage).toEqual({ totalWithPrereqs: 2, cleanParsed: 1, pct: 50 });
    expect(parsed.unparsedNotes.MATH2010).toEqual(["permission of instructor"]);
  });
});
