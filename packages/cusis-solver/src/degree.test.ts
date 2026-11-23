import {
  type Intake,
  loadPilotRequirements,
  type PilotProgramme,
  type RequirementSet,
} from "@vibechecker/cusis-requirements";
import fc from "fast-check";
import { expect, it } from "vitest";
import studentsJson from "../../../data/cusis/fixtures/students.json" with { type: "json" };
import { type AuditItem, auditProgress, type PlanningTerm, planDegree } from "./index.ts";
import {
  course,
  offering,
  policy,
  prereq,
  proof,
  section,
  source,
  studyRule,
} from "./test-fixtures.ts";

const planningTerms: PlanningTerm[] = [
  { code: "2420", academicYear: 2026, session: "term1", availability: "published" },
  { code: "2430", academicYear: 2026, session: "term2", availability: "published" },
  { code: "2460", academicYear: 2027, session: "term1", availability: "future" },
];
const setFor = (rule: RequirementSet["requirements"]): RequirementSet => ({
  schemaVersion: 1,
  revision: 1,
  id: "fixture",
  title: "Fixture",
  intake: policy.intake,
  requirements: rule,
});

it("reserves a scarce prior slot for a required prerequisite before a flexible request", () => {
  const a = course("TEST1001", [
    offering("2420", [section("1", 500)]),
    offering("2430", [section("2", 500, ["2027-01-11"])], 2026, "Term 2"),
  ]);
  const p = course("TEST1002", [offering("2420", [section("3", 600)])]);
  const b = course(
    "TEST1003",
    [offering("2430", [section("4", 700, ["2027-01-11"])], 2026, "Term 2")],
    prereq(p.code),
  );
  const plan = planDegree({
    catalog: [a, p, b],
    policy,
    requirements: [],
    completed: [],
    requiredCourses: [a.code, b.code],
    terms: [{ ...planningTerms[0]!, committedUnits: 15 }, planningTerms[1]!],
  });
  expect(plan.unscheduled).toEqual([]);
  expect(plan.terms.map((term) => term.courses.map(({ code }) => code))).toEqual([
    [p.code],
    [a.code, b.code],
  ]);
});

it("excludes a college elective from the CHLL credit pool and elective PE from the required PE pool", () => {
  const { requirements } = loadPilotRequirements(
    { programme: "chll", intake: "2026-27", college: "new-asia" },
    "draft",
  );
  const results = flatten(
    auditProgress({
      requirements,
      completed: [
        { code: "GENA2142", units: 2 },
        { code: "PHED1066", units: 1, termCode: "2420" },
        { code: "PHED1050", units: 1, termCode: "2430" },
      ],
    }).items,
  );
  expect(results.find((item) => item.id === "new-asia-elective")).toMatchObject({
    status: "remaining",
    credits: [],
  });
  expect(results.find((item) => item.id === "university-pe")).toMatchObject({
    status: "remaining",
    remainingUnits: 2,
  });
});
function flatten(items: AuditItem[]): AuditItem[] {
  return items.flatMap((item) => [item, ...flatten(item.children)]);
}

for (const student of studentsJson) {
  it("sequences prerequisites and audits " + student.id, () => {
    const [first, second] = student.chain as [string, string];
    const { requirements, policy, programmeNames } = loadPilotRequirements(
      {
        programme: student.programme as PilotProgramme,
        intake: student.intake as Intake,
        college: "new-asia",
      },
      "draft",
    );
    const catalog = [
      course(first, [offering("2420", [section("1", 500)])]),
      course(
        second,
        [
          offering("2420", [section("2", 610)]),
          offering("2430", [section("3", 610, ["2027-01-11"])], 2026, "Term 2"),
        ],
        prereq(first),
      ),
    ];
    const input = {
      catalog,
      terms: planningTerms,
      requirements,
      policy,
      programmeNames,
      completed: student.completed,
      requiredCourses: [second],
    };
    const result = planDegree(input);
    expect(result.terms.map((term) => term.courses.map((entry) => entry.code))).toEqual([
      [first],
      [second],
    ]);
    expect(result.unscheduled).toEqual([]);
    const items = flatten(result.audit.items);
    expect(
      items.some((item) => item.status === "satisfied" && item.source.url.includes("cuhk.edu.hk")),
    ).toBe(true);
    expect(items.some((item) => item.reason === "planned-credit")).toBe(true);
    expect(result.audit.draftRules).toBe(true);
    expect(result).toEqual(planDegree(input));
  });
}

it("carries forward only observed seasons, labels estimates, and reserves annual and probation limits", () => {
  const a = course("TEST1001", [offering("2420", [section("1", 500)])]);
  const b = course("TEST1002", [], prereq(a.code));
  const observed = course(b.code, [offering("2380", [section("2", 600)], 2025)]);
  const result = planDegree({
    catalog: [a, b],
    history: [{ courses: [observed] }],
    requirements: [],
    policy,
    completed: [],
    earlierLoad: { 2026: 35 },
    requiredCourses: [b.code],
    terms: [
      { ...planningTerms[0]!, committedUnits: 1, probation: "first" },
      ...planningTerms.slice(1),
    ],
  });
  expect(result.terms.map((term) => term.units)).toEqual([4, 3]);
  expect(result.terms[0]!.maxUnits).toBe(12);
  expect(result.terms[0]!.timetable).toBeDefined();
  expect(result.terms[1]!.courses).toMatchObject([
    { code: b.code, offering: "estimated", estimatedFrom: "2380" },
  ]);
  expect(result.terms[1]!.timetable).toBeUndefined();
});

it("adds simultaneous prerequisites and keeps exclusions and unknown requirements out of the plan", () => {
  const a = course("TEST1001", [offering("2420", [section("1", 500)])]);
  const b = course("TEST1002", [offering("2420", [section("2", 600)])], {
    kind: "corequisite",
    rule: proof(a.code),
  });
  const c = course("TEST1003", [offering("2430", [section("3", 700)], 2026, "Term 2")], {
    kind: "exclusion",
    rule: proof(b.code),
  });
  const d = course("TEST1004", [offering("2430", [section("4", 800)], 2026, "Term 2")], {
    kind: "unparsed",
    text: "Review required",
    status: "check manually",
  });
  const plan = planDegree({
    catalog: [a, b, c, d],
    terms: planningTerms,
    requirements: [],
    policy,
    completed: [],
    requiredCourses: [b.code, c.code, d.code],
  });
  expect(plan.terms[0]!.courses.map(({ code }) => code)).toEqual([a.code, b.code]);
  expect(plan.unscheduled).toEqual([
    { code: c.code, reason: "ineligible-or-conflict" },
    { code: d.code, reason: "manual-review" },
  ]);
});

it("cannot use one credit in two exclusive requirements and finds a valid alternate allocation", () => {
  const a = "TEST1001",
    b = "TEST1002";
  const choose = studyRule("broad", { kind: "chooseUnits", from: { codes: [a, b] }, minUnits: 3 });
  const narrow = studyRule("narrow", { kind: "chooseUnits", from: { codes: [a] }, minUnits: 3 });
  const combined = setFor(studyRule("subject", { kind: "allOf", children: [choose, narrow] }));
  const both = auditProgress({
    requirements: [combined],
    completed: [
      { code: a, units: 3 },
      { code: b, units: 3 },
    ],
  });
  expect(both.status).toBe("satisfied");
  expect(both.items[0]!.children.map((item) => item.credits.map((entry) => entry.code))).toEqual([
    [b],
    [a],
  ]);
  const overlap = auditProgress({ requirements: [combined], completed: [{ code: a, units: 3 }] });
  expect(overlap.status).toBe("at-risk");
  expect(overlap.items[0]!.children[1]!.reason).toBe("overlapping-credit");
  expect(overlap.items[0]!.children[1]!.credits).toEqual([]);
});

it("honours unit caps, exclusions, buckets, distinct terms and a separate overall credit total", () => {
  const [a, b, c, d, e] = ["TEST1001", "TEST1002", "TEST1003", "TEST1004", "TEST1005"];
  const rule = studyRule("distribution", {
    kind: "chooseUnits",
    from: { patterns: [{ subject: "TEST", minLevel: 1 }] },
    minUnits: 6,
    exclude: { codes: [e] },
    caps: [{ from: { codes: [a, b] }, maxUnits: 3, maxCourses: 1 }],
    buckets: [{ from: { codes: [c, d] }, minCourses: 1 }],
    distinctTerms: 2,
  });
  const requirements = [
    {
      ...setFor(rule),
      overlays: [
        studyRule("degree-total", { kind: "chooseUnits", from: { all: true }, minUnits: 6 }),
      ],
    },
  ];
  const completed = [
    { code: a!, units: 2, termCode: "2420" },
    { code: b!, units: 3, termCode: "2420" },
    { code: e!, units: 3 },
  ];
  const pending = [{ code: c!, units: 3, termCode: "2430", estimated: true }];
  const audit = auditProgress({ requirements, completed, planned: pending });
  expect(audit.items.map((item) => item.status)).toEqual(["at-risk", "satisfied"]);
  expect(audit.items[0]!.credits.map((item) => item.code)).toEqual([b, c]);
  const onlySameTerm = auditProgress({
    requirements,
    completed: [...completed, { code: d!, units: 3, termCode: "2420" }],
  });
  expect(onlySameTerm.items[0]!.status).toBe("remaining");
  const termUnknown = auditProgress({
    requirements,
    completed: [...completed, { code: d!, units: 3 }],
  });
  expect(termUnknown.items[0]!.reason).toBe("missing-term");
});

it("never places a known prerequisite in the same or a later term across randomized dependency graphs", () => {
  fc.assert(
    fc.property(fc.array(fc.nat(20), { minLength: 2, maxLength: 9 }), (parents) => {
      const codes = parents.map((_, index) => "TEST" + (2000 + index));
      const catalog = codes.map((code, index) =>
        course(
          code,
          [
            offering("2420", [section(String(index), 420 + index * 55)]),
            offering(
              "2430",
              [section(String(index), 420 + index * 55, ["2027-01-11"])],
              2026,
              "Term 2",
            ),
          ],
          index ? prereq(codes[parents[index]! % index]!) : undefined,
        ),
      );
      const terms = [
        ...planningTerms,
        { code: "2470", academicYear: 2027, session: "term2", availability: "future" } as const,
      ];
      const result = planDegree({
        catalog,
        terms,
        requirements: [],
        policy,
        completed: [],
        requiredCourses: codes,
      });
      const seen = new Set<string>();
      expect(result.terms[0]?.courses.some((entry) => entry.code === codes[0])).toBe(true);
      for (const term of result.terms) {
        expect(term.units).toBeLessThanOrEqual(policy.regularMax);
        for (const entry of term.courses) {
          const i = codes.indexOf(entry.code);
          expect(seen.has(entry.code)).toBe(false);
          if (i) expect(seen.has(codes[parents[i]! % i]!)).toBe(true);
        }
        term.courses.forEach((entry) => seen.add(entry.code));
        if (term.term.availability === "published") {
          const intervals = term
            .timetable!.courses.flatMap((entry) =>
              entry.sections.flatMap((section) => section.meetings),
            )
            .map((meeting) =>
              meeting.kind === "scheduled" ? [meeting.startMinute, meeting.endMinute] : [],
            );
          for (const [i, current] of intervals.entries()) {
            expect(
              intervals
                .slice(0, i)
                .every((other) => current[0]! >= other[1]! || current[1]! <= other[0]!),
            ).toBe(true);
          }
        }
      }
    }),
    { seed: 48802, numRuns: 100 },
  );
});
