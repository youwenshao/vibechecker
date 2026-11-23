import {
  type Intake,
  loadPilotRequirements,
  type PilotProgramme,
} from "@vibechecker/cusis-requirements";
import { type PlanningTerm, planDegree, solveTerm } from "@vibechecker/cusis-solver";
import students from "../../../../data/cusis/fixtures/students.json" with { type: "json" };
import { catalogPin } from "./pin.ts";
import { fetchSnapshot } from "./source.ts";

const terms: PlanningTerm[] = [
  { code: "2420", academicYear: 2026, session: "term1", availability: "published" },
  { code: "2430", academicYear: 2026, session: "term2", availability: "published" },
  { code: "2460", academicYear: 2027, session: "term1", availability: "future" },
  { code: "2470", academicYear: 2027, session: "term2", availability: "future" },
  { code: "2500", academicYear: 2028, session: "term1", availability: "future" },
  { code: "2510", academicYear: 2028, session: "term2", availability: "future" },
  { code: "2540", academicYear: 2029, session: "term1", availability: "future" },
  { code: "2550", academicYear: 2029, session: "term2", availability: "future" },
];
const runs = 30;
const preferences = { dayWeight: 25, early: { before: 600, weight: 1 } };

function measure<T>(action: () => T) {
  let last = action();
  for (let warmup = 1; warmup < 5; warmup++) last = action();
  const times: number[] = [];
  for (let sample = 0; sample < runs; sample++) {
    const start = performance.now();
    last = action();
    times.push(performance.now() - start);
  }
  times.sort((a, b) => a - b);
  return { last, p95: times[Math.ceil(runs * 0.95) - 1]! };
}

const snapshot = await fetchSnapshot(catalogPin);
const catalog = snapshot.catalogs.flatMap((subject) => subject.courses);
const measurements = students.map((student) => {
  const pilot = loadPilotRequirements(
    {
      programme: student.programme as PilotProgramme,
      intake: student.intake as Intake,
      college: "new-asia",
    },
    "draft",
  );
  const term = measure(() =>
    solveTerm({
      catalog,
      termCode: student.timetableTerm,
      courses: student.timetableCourses.map((code) => ({ code })),
      completed: student.completed.map((course) => course.code),
      programmeNames: pilot.programmeNames,
      topK: 3,
      preferences,
    }),
  );
  const degree = measure(() =>
    planDegree({
      ...pilot,
      catalog,
      terms,
      completed: student.completed,
      requiredCourses: student.chain,
      preferences,
    }),
  );
  const degreeCourses = degree.last.terms.flatMap((term) => term.courses);
  const estimated = degreeCourses.filter((course) => course.offering === "estimated").length;
  if (
    term.last.status !== "solved" ||
    !term.last.searchComplete ||
    !degree.last.searchComplete ||
    degreeCourses.length < 10 ||
    !estimated
  )
    throw new Error("Incomplete benchmark workload for " + student.id);
  return {
    student: student.id,
    termP95ms: Number(term.p95.toFixed(2)),
    degreeP95ms: Number(degree.p95.toFixed(2)),
    timetables: term.last.timetables.length,
    degreeCourses: degreeCourses.length,
    estimated,
    passes: term.p95 < 500 && degree.p95 < 3_000,
  };
});
console.log(
  JSON.stringify(
    { catalogSha: snapshot.sha, courses: catalog.length, runs, measurements },
    null,
    2,
  ),
);
if (measurements.some((result) => !result.passes)) process.exitCode = 1;
