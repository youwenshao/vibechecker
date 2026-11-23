import type { SubjectCatalog } from "./catalog.ts";
import { hasParsedRequirement, hasUnparsedRequirement, type Requirement } from "./requirements.ts";

export type Coverage = {
  subject: string;
  total: number;
  parsed: number;
  partial: number;
  unparsed: number;
};

export function prerequisiteCoverage(catalogs: readonly SubjectCatalog[]): Coverage[] {
  const bySubject = new Map<string, Map<string, Requirement>>();
  for (const catalog of catalogs) {
    const rules = bySubject.get(catalog.subject) ?? new Map<string, Requirement>();
    bySubject.set(catalog.subject, rules);
    for (const course of catalog.courses) {
      const requirement = course.requirements;
      if (requirement) rules.set(requirement.source.trim(), requirement.rule);
      for (const offering of course.offerings) {
        for (const section of offering.sections) {
          const requirement = section.requirements;
          if (requirement) rules.set(requirement.source.trim(), requirement.rule);
        }
      }
    }
  }

  return [...bySubject]
    .sort(([a], [b]) => a.localeCompare(b, "en"))
    .map(([subject, rules]) => {
      const row = { subject, total: rules.size, parsed: 0, partial: 0, unparsed: 0 };
      for (const rule of rules.values()) {
        if (!hasUnparsedRequirement(rule)) row.parsed++;
        else if (hasParsedRequirement(rule)) row.partial++;
        else row.unparsed++;
      }
      return row;
    });
}
