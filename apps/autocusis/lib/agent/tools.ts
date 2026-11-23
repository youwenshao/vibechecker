import { randomUUID } from "node:crypto";
import type { Course } from "@vibechecker/cusis-catalog";
import { loadPilotRequirements } from "@vibechecker/cusis-requirements";
import {
  auditProgress,
  type AuditItem,
  type HardConstraint,
  planDegree,
  type PlanningTerm,
  solveTerm,
} from "@vibechecker/cusis-solver";
import { tool } from "ai";
import type { z } from "zod";
import { redact } from "./guard.ts";
import { strictInput, toolInputs } from "./schema.ts";
import type { Catalog, Constraints, Profile, Proposal, SavedPlan, ToolResult } from "./types.ts";

const defaults: Constraints = {
  daysOff: [],
  blocked: [],
  maxDailyMinutes: 0,
  openSeats: false,
  dayWeight: 0,
  earlyBefore: 0,
  earlyWeight: 0,
  lateAfter: 0,
  lateWeight: 0,
};
const programmeNames = {
  aist: "Artificial Intelligence: Systems and Technologies",
  csci: "Computer Science",
  chll: "Chinese Language and Literature",
};
const scheduleTools = [
  "search_courses",
  "get_course",
  "solve_term",
  "update_profile",
  "set_constraints",
] as const;
const degreeTools = ["plan_degree", "audit_progress", "explain_requirement"] as const;
const writes = ["update_profile", "set_constraints", "save_plan"] as const;
type WriteTool = (typeof writes)[number];
const reason = (status: string) => ({ status });

function solverConstraints(input: Constraints) {
  const constraints: HardConstraint[] = [
    ...input.daysOff.map((weekday) => ({
      id: `day-off-${weekday}`,
      kind: "dayOff" as const,
      weekday,
    })),
    ...input.blocked.map((block, index) => ({
      id: `blocked-${index + 1}`,
      kind: "blocked" as const,
      ...block,
    })),
  ];
  if (input.maxDailyMinutes)
    constraints.push({
      id: "max-daily-minutes",
      kind: "maxDailyMinutes",
      minutes: input.maxDailyMinutes,
    });
  if (input.openSeats) constraints.push({ id: "open-seats", kind: "openSeats" });
  return {
    constraints,
    preferences: {
      dayWeight: input.dayWeight,
      early: { before: input.earlyBefore, weight: input.earlyWeight },
      late: { after: input.lateAfter, weight: input.lateWeight },
    },
  };
}

function findItem(items: readonly AuditItem[], id: string): AuditItem | undefined {
  for (const item of items) {
    if (item.id === id) return item;
    const child = findItem(item.children, id);
    if (child) return child;
  }
}

function planningTerms(terms: z.infer<typeof toolInputs.plan_degree>["terms"], catalog: Course[]) {
  const published = new Map(
    catalog.flatMap((course) =>
      course.offerings.map((offering) => [offering.termCode, offering] as const),
    ),
  );
  const seen = new Set<string>();
  const sessions = new Set<string>();
  const result: PlanningTerm[] = [];
  for (const term of terms) {
    const session = `${term.academicYear}/${term.session}`;
    const actual = published.get(term.code);
    const label = { term1: "Term 1", term2: "Term 2", summer: "Summer Session" }[term.session];
    if (
      seen.has(term.code) ||
      sessions.has(session) ||
      (actual &&
        (actual.academicYear !== term.academicYear || !actual.termName.endsWith(` ${label}`)))
    )
      return null;
    seen.add(term.code);
    sessions.add(session);
    result.push({ ...term, availability: actual ? "published" : "future" });
  }
  return result;
}

export function plannerTools(context: {
  snapshot: string;
  catalog: Catalog;
  profile: Profile | null;
  constraints: Constraints | null;
  signal: AbortSignal;
  identifiers: readonly string[];
  rulesMode: "production" | "draft";
}) {
  const { snapshot, catalog, profile, signal } = context;
  const results: ToolResult[] = [];
  const plans = new Map<string, SavedPlan>();
  const completed =
    profile?.completed.map(({ termCode, ...credit }) => ({
      ...credit,
      ...(termCode ? { termCode } : {}),
    })) ?? [];
  const programme = profile?.programme;
  const intake = profile?.intake;
  const college = profile?.college;
  const degreeContext = programme && programme !== "unknown" && intake && intake !== "unknown";
  const names = programme && programme !== "unknown" ? [programme, programmeNames[programme]] : [];
  let remainingReads = 8;
  let audit: ReturnType<typeof auditProgress> | undefined;

  function requirements() {
    if (!degreeContext || !college || college === "unknown") return;
    try {
      return loadPilotRequirements({ programme, intake, college }, context.rulesMode);
    } catch {
      return;
    }
  }
  function read<T extends z.ZodType>(
    schema: T,
    description: string,
    execute: (args: z.output<T>) => unknown,
  ) {
    return tool({
      strict: true,
      description,
      inputSchema: strictInput(schema),
      async execute(args) {
        signal.throwIfAborted();
        if (remainingReads-- <= 0) return reason("tool_limit");
        return await execute(args);
      },
    });
  }
  const tools = {
    search_courses: read(
      toolInputs.search_courses,
      "Find catalog courses by title, instructor or code.",
      async ({ query }) => {
        const safeQuery = redact(query, context.identifiers);
        if (safeQuery.includes("[redacted]")) return reason("invalid_query");
        const data = await catalog.search(snapshot, safeQuery, signal);
        results.push({ tool: "search_courses", data });
        return data.slice(0, 6).map(({ code, title, units }) => ({
          code,
          title: redact(title, context.identifiers).slice(0, 100),
          units,
        }));
      },
    ),
    get_course: read(
      toolInputs.get_course,
      "Look up a catalog course and its published offering terms.",
      async ({ code }) => {
        const [data] = await catalog.courses(
          snapshot,
          { codes: [code], allOfferings: true },
          signal,
        );
        if (!data) return reason("unknown_course");
        results.push({ tool: "get_course", data });
        return {
          code,
          title: redact(data.title, context.identifiers).slice(0, 100),
          units: data.units,
          terms: data.offerings.map(({ termCode }) => termCode).slice(0, 12),
          prerequisites: data.requirements ? "See catalog details" : "None listed at course level",
        };
      },
    ),
    solve_term: read(
      toolInputs.solve_term,
      "Find feasible schedules for a published term. Supply all constraints, including any saved ones still desired.",
      async (input) => {
        const codes = input.courses.map(({ code }) => code);
        if (new Set(codes).size !== codes.length) return reason("duplicate_courses");
        const catalogCourses = await catalog.courses(
          snapshot,
          { codes, terms: [input.termCode] },
          signal,
        );
        const data = solveTerm({
          catalog: catalogCourses,
          termCode: input.termCode,
          courses: input.courses,
          completed: completed.map(({ code }) => code),
          programmeNames: names,
          ...solverConstraints(input.constraints),
        });
        if (data.status !== "solved") {
          results.push({ tool: "solve_term", data });
          return data;
        }
        const resultId = randomUUID();
        plans.set(resultId, { tool: "solve_term", resultId, data });
        results.push({ tool: "solve_term", resultId, data });
        return {
          status: data.status,
          resultId,
          alternatives: data.timetables.length,
          searchComplete: data.searchComplete,
        };
      },
    ),
    plan_degree: read(
      toolInputs.plan_degree,
      "Plan the student's degree over specific upcoming terms.",
      async (input) => {
        const rules = requirements();
        if (!rules) return reason("requirements_pending_review");
        const catalogCourses = await catalog.courses(snapshot, { allOfferings: true }, signal);
        const terms = planningTerms(input.terms, catalogCourses);
        if (!terms) return reason("invalid_terms");
        const data = planDegree({
          ...rules,
          ...input,
          catalog: catalogCourses,
          completed,
          terms: terms.map((term) => ({
            ...term,
            constraints: solverConstraints(context.constraints ?? defaults).constraints,
          })),
          preferences: solverConstraints(context.constraints ?? defaults).preferences,
        });
        const resultId = randomUUID();
        const result = { tool: "plan_degree", resultId, data } as const;
        plans.set(resultId, result);
        results.push(result);
        return {
          status: data.status,
          resultId,
          draftRules: data.audit.draftRules,
          unscheduled: data.unscheduled.slice(0, 8),
        };
      },
    ),
    audit_progress: read(
      toolInputs.audit_progress,
      "Audit confirmed completed courses against versioned requirements.",
      () => {
        const rules = requirements();
        if (!rules) return reason("requirements_pending_review");
        audit ??= auditProgress({ ...rules, completed });
        results.push({ tool: "audit_progress", data: audit });
        return {
          status: audit.status,
          draftRules: audit.draftRules,
          requirements: audit.items.map(({ id, status }) => ({ id, status })),
        };
      },
    ),
    explain_requirement: read(
      toolInputs.explain_requirement,
      "Find a degree audit requirement by its rule ID.",
      ({ id }) => {
        const rules = requirements();
        if (!rules) return reason("requirements_pending_review");
        audit ??= auditProgress({ ...rules, completed });
        const data = findItem(audit.items, id);
        if (!data) return reason("unknown_requirement");
        results.push({ tool: "explain_requirement", data });
        return {
          status: data.status,
          title: data.title.slice(0, 120),
          reason: data.reason,
          remainingUnits: data.remainingUnits,
        };
      },
    ),
    update_profile: tool({
      strict: true,
      needsApproval: true,
      inputSchema: strictInput(toolInputs.update_profile),
      description:
        "Propose replacing the profile with explicitly stated details. Preserve unchanged fields and never assume a course was completed.",
    }),
    set_constraints: tool({
      strict: true,
      needsApproval: true,
      inputSchema: strictInput(toolInputs.set_constraints),
      description:
        "Propose replacing saved schedule constraints when requested. Use zero for unused numeric preferences.",
    }),
    save_plan: tool({
      strict: true,
      needsApproval: true,
      inputSchema: strictInput(toolInputs.save_plan),
      description: "Propose saving a plan produced by a solver in this turn using its result ID.",
    }),
  };

  async function proposal(name: string, input: unknown): Promise<Proposal | undefined> {
    if (!(writes as readonly string[]).includes(name)) return;
    const toolName = name as WriteTool;
    if (toolName === "update_profile") {
      const parsed = toolInputs.update_profile.safeParse(input);
      if (!parsed.success) return;
      const entries = parsed.data.completed;
      if (new Set(entries.map(({ code }) => code)).size !== entries.length) return;
      const courses = new Map<string, Course>();
      for (let offset = 0; offset < entries.length; offset += 40) {
        for (const course of await catalog.courses(
          snapshot,
          { codes: entries.slice(offset, offset + 40).map(({ code }) => code) },
          signal,
        )) {
          courses.set(course.code, course);
        }
      }
      if (
        entries.some(({ code, units }) => {
          const course = courses.get(code);
          return !course || units < course.units.min || units > course.units.max;
        })
      )
        return;
      return { tool: toolName, arguments: parsed.data };
    }
    if (toolName === "set_constraints") {
      const parsed = toolInputs.set_constraints.safeParse(input);
      return parsed.success ? { tool: toolName, arguments: parsed.data } : undefined;
    }
    const parsed = toolInputs.save_plan.safeParse(input);
    if (!parsed.success) return;
    const plan = plans.get(parsed.data.resultId);
    return plan ? { tool: toolName, arguments: parsed.data, plan } : undefined;
  }

  function activeTools(): Array<keyof typeof tools> {
    return [
      ...scheduleTools,
      ...(degreeContext ? degreeTools : []),
      ...(plans.size ? ["save_plan" as const] : []),
    ];
  }
  return { tools, activeTools, proposal, results };
}
