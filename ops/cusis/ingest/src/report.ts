import { type Coverage, prerequisiteCoverage } from "@vibechecker/cusis-catalog";
import type { Snapshot } from "./source.ts";

function row(counts: Coverage) {
  const ratio = counts.total ? ((100 * counts.parsed) / counts.total).toFixed(1) + "%" : "—";
  return (
    "| " +
    [counts.subject, counts.total, counts.parsed, counts.partial, counts.unparsed, ratio].join(
      " | ",
    ) +
    " |"
  );
}

export function coverageReport(snapshot: Snapshot) {
  const coverage = prerequisiteCoverage(snapshot.catalogs);
  const totals = { subject: "**Total**", total: 0, parsed: 0, partial: 0, unparsed: 0 };
  for (const item of coverage) {
    totals.total += item.total;
    totals.parsed += item.parsed;
    totals.partial += item.partial;
    totals.unparsed += item.unparsed;
  }
  return [
    "# AutoCUSIS prerequisite parser coverage",
    "",
    "This report covers " +
      snapshot.sourceFiles +
      " schema-v3 files published by EagleZhen. The newest source scrape was " +
      snapshot.scrapedAt +
      ". [Pinned upstream commit](https://github.com/EagleZhen/another-cuhk-course-planner/commit/" +
      snapshot.sha +
      ")",
    "",
    "Each subject counts distinct nonempty course and section enrolment requirement texts. A partial parse retains both " +
      "recognised conditions and fragments that require manual review. A dash indicates a subject with zero requirement texts.",
    "",
    "| Subject | Distinct texts | Fully parsed | Partial | Unparsed | Fully parsed share |",
    "| --- | ---: | ---: | ---: | ---: | ---: |",
    row(totals),
    ...coverage.map(row),
    "",
  ].join("\n");
}
