import { expect, it } from "vitest";
import { loadPilotRequirements, matchesCourse, parseRequirementSet, visitRules } from "./index.ts";

for (const programme of ["aist", "chll", "csci"] as const) {
  for (const intake of ["2025-26", "2026-27"] as const) {
    it("validates source and review metadata for " + programme + " " + intake, () => {
      const input = { programme, intake, college: "new-asia" } as const;
      expect(() => loadPilotRequirements(input)).toThrow(/Unreviewed rule/);
      const draft = loadPilotRequirements(input, "draft");
      expect(draft.requirements.map((set) => set.id)).toEqual([
        programme,
        "university-core",
        "new-asia",
      ]);
      expect(draft.policy).toMatchObject({ intake, annualMax: 39, regularMax: 18, summerMax: 6 });
      for (const set of draft.requirements) {
        for (const root of [set.requirements, ...(set.overlays ?? [])]) {
          visitRules(root, (rule) => {
            expect(new URL(rule.source.url).hostname).toMatch(/(^|\.)cuhk\.edu\.hk$/);
            expect(rule.verifiedBy).toBeNull();
            expect(rule.verifiedAt).toBeNull();
          });
        }
      }
    });
  }
}

it("enforces review pairs and rejects duplicate rule identities", () => {
  const { requirements } = loadPilotRequirements(
    { programme: "chll", intake: "2026-27", college: "new-asia" },
    "draft",
  );
  const set = requirements[0]!;
  visitRules(set.requirements, (rule) => {
    rule.verifiedBy = "Fixture reviewer";
    rule.verifiedAt = "2026-11-24";
  });
  expect(parseRequirementSet(set).id).toBe("chll");
  set.requirements.verifiedBy = null;
  expect(() => parseRequirementSet(set, "draft")).toThrow(/Incomplete review/);
  set.requirements.verifiedAt = null;
  expect(() => parseRequirementSet({ ...set, overlays: [set.requirements] }, "draft")).toThrow(
    /Duplicate rule/,
  );
});

it("matches exact levels and subject patterns with suffixed codes", () => {
  const selector = { patterns: [{ subject: "ECON", minLevel: 3, maxLevel: 4 }] };
  expect(matchesCourse("ECON3120A", selector)).toBe(true);
  expect(matchesCourse("ECON2999", selector)).toBe(false);
  expect(matchesCourse("ECON5001", selector)).toBe(false);
  expect(matchesCourse("MATH3120", selector)).toBe(false);
});
