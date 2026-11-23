import fc from "fast-check";
import { expect, it } from "vitest";
import { solveTerm, type TermResult } from "./index.ts";
import { course, offering, prereq, proof, section } from "./test-fixtures.ts";

const termCode = "2420";
function solved(result: TermResult) {
  if (result.status !== "solved") throw new Error("Expected a solved fixture");
  expect(result.searchComplete).toBe(true);
  return result.timetables;
}

it("returns distinct preferred timetables and uses only the matching lecture and tutorial cohort", () => {
  const catalog = [
    course("CSCI2100", [
      offering(termCode, [
        section("1", 480),
        section("2", 600, undefined, { label: "AT01", component: "TUT" }),
        section("3", 700, undefined, { label: "B", cohort: "B" }),
        section("4", 800, undefined, { label: "BT01", cohort: "B", component: "TUT" }),
      ]),
    ]),
  ];
  const input = {
    catalog,
    termCode,
    courses: [{ code: "CSCI2100" }],
    preferences: { early: { before: 660, weight: 1 } },
    topK: 3,
  };
  expect(
    solved(solveTerm(input)).map((t) => t.courses[0]!.sections.map((s) => s.classNumber)),
  ).toEqual([
    ["3", "4"],
    ["1", "2"],
  ]);
  expect(solveTerm(input)).toEqual(solveTerm(input));
});

it("shrinks a proven conflict and applies blocked dates and daily hours", () => {
  const catalog = ["CSCI2100", "CSCI3100", "CSCI3130"].map((code, i) =>
    course(code, [offering(termCode, [section(String(i), 600 + 50 * i)])]),
  );
  const result = solveTerm({
    catalog,
    termCode,
    courses: catalog.map(({ code }) => ({ code })),
    constraints: [
      { id: "hours", kind: "maxDailyMinutes", minutes: 95 },
      { id: "unrelated", kind: "dayOff", weekday: 2 },
    ],
  });
  expect(result).toEqual({
    status: "infeasible",
    conflict: [
      { kind: "course", code: "CSCI3100" },
      { kind: "course", code: "CSCI3130" },
      { kind: "constraint", id: "hours" },
    ],
  });
  expect(
    solveTerm({
      catalog,
      termCode,
      courses: [{ code: "CSCI2100" }],
      constraints: [
        {
          id: "appointment",
          kind: "blocked",
          weekday: 1,
          dates: ["2026-09-14"],
          startMinute: 600,
          endMinute: 700,
        },
      ],
    }).status,
  ).toBe("solved");
});

it("requires prior prerequisites, accepts simultaneous co-requisites, and surfaces unknown rules and times", () => {
  const base = course("CSCI2100", [offering(termCode, [section("1", 500)])]);
  const dependent = course(
    "CSCI3100",
    [offering(termCode, [section("2", 600)])],
    prereq(base.code),
  );
  const companion = course("CSCI3150", [offering(termCode, [section("3", 700)])], {
    kind: "corequisite",
    rule: proof(base.code),
  });
  const input = { catalog: [base, dependent, companion], termCode };
  expect(
    solveTerm({ ...input, courses: [{ code: base.code }, { code: dependent.code }] }).status,
  ).toBe("infeasible");
  expect(
    solveTerm({ ...input, courses: [{ code: base.code }, { code: companion.code }] }).status,
  ).toBe("solved");
  for (const entry of [
    course("CSCI4000", [offering(termCode, [section("4", 500)])], {
      kind: "unparsed",
      text: "Consent",
      status: "check manually",
    }),
    course("CSCI4000", [offering(termCode, [section("4", 500, undefined, { meetings: [] })])]),
  ]) {
    expect(solveTerm({ catalog: [entry], termCode, courses: [{ code: entry.code }] })).toEqual({
      status: "manual-review",
      courses: [entry.code],
    });
  }
});

it("agrees with exhaustive conflict and top-k ranking over randomized weeks and sections", () => {
  const option = fc.record({
    slot: fc.integer({ min: 0, max: 7 }),
    week: fc.integer({ min: 0, max: 3 }),
  });
  fc.assert(
    fc.property(
      fc.array(fc.array(option, { minLength: 1, maxLength: 3 }), { minLength: 1, maxLength: 5 }),
      (domains) => {
        const codes = domains.map((_, i) => "TEST" + (1000 + i));
        const dates = ["2026-09-07", "2026-09-14", "2026-09-21", "2026-09-28"];
        const catalog = domains.map((entries, i) =>
          course(codes[i]!, [
            offering(
              termCode,
              entries.map((item, j) =>
                section(String(j), 500 + item.slot * 25, [dates[item.week]!]),
              ),
            ),
          ]),
        );
        const before = 600;
        const brute: number[] = [];
        function enumerate(i: number, chosen: (typeof domains)[number]) {
          const next = domains[i];
          if (!next) {
            brute.push(
              chosen.reduce(
                (sum, { slot }) => sum + Math.max(0, Math.min(50, before - (500 + slot * 25))),
                0,
              ),
            );
            return;
          }
          for (const opt of next) {
            if (
              chosen.every(
                (other) => opt.week !== other.week || Math.abs(opt.slot - other.slot) >= 2,
              )
            )
              enumerate(i + 1, [...chosen, opt]);
          }
        }
        enumerate(0, []);
        const result = solveTerm({
          catalog,
          termCode,
          topK: 3,
          courses: codes.map((code) => ({ code })),
          preferences: { early: { before, weight: 1 } },
        });
        if (!brute.length) return result.status === "infeasible";
        const actual = solved(result);
        expect(actual.map((schedule) => schedule.penalty)).toEqual(
          brute.sort((a, b) => a - b).slice(0, 3),
        );
        for (const schedule of actual) {
          const picked = schedule.courses.map(
            (entry, i) => domains[i]![Number(entry.sections[0]!.classNumber)]!,
          );
          for (const [i, entry] of picked.entries()) {
            expect(
              picked
                .slice(0, i)
                .every(
                  (prior) => prior.week !== entry.week || Math.abs(prior.slot - entry.slot) >= 2,
                ),
            ).toBe(true);
          }
        }
        return true;
      },
    ),
    { numRuns: 120, seed: 48921 },
  );
});
