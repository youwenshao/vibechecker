import { z } from "zod";
import type { CatalogCourse, CourseSection, Meeting, Weekday } from "./catalog";

export type PrereqNode =
  | { type: "course"; code: string }
  | { type: "allOf"; children: PrereqNode[] }
  | { type: "anyOf"; children: PrereqNode[] }
  | { type: "unparsed"; raw: string };

const COURSE_CODE_RE = /^[A-Z]{4}\d{4}$/;

type Token =
  | { kind: "lparen" }
  | { kind: "rparen" }
  | { kind: "and" }
  | { kind: "or" }
  | { kind: "course"; code: string }
  | { kind: "word"; text: string };

function tokenizePrereq(input: string): Token[] {
  const tokens: Token[] = [];
  let i = 0;
  while (i < input.length) {
    const ch = input[i];
    if (/\s/.test(ch)) {
      i += 1;
      continue;
    }
    if (ch === "(") {
      tokens.push({ kind: "lparen" });
      i += 1;
      continue;
    }
    if (ch === ")") {
      tokens.push({ kind: "rparen" });
      i += 1;
      continue;
    }
    if (ch === ";" || ch === ",") {
      tokens.push({ kind: "and" });
      i += 1;
      continue;
    }
    if (ch === "/") {
      tokens.push({ kind: "or" });
      i += 1;
      continue;
    }
    let j = i;
    while (j < input.length && !/[\s(),;/]/.test(input[j])) j += 1;
    const raw = input.slice(i, j);
    const upper = raw.toUpperCase();
    if (upper === "AND") tokens.push({ kind: "and" });
    else if (upper === "OR") tokens.push({ kind: "or" });
    else if (COURSE_CODE_RE.test(upper)) tokens.push({ kind: "course", code: upper });
    else tokens.push({ kind: "word", text: raw });
    i = j;
  }
  return tokens;
}

export function parsePrerequisiteText(raw: string): PrereqNode | null {
  let cleaned = raw
    .trim()
    .replace(/^prerequisite[s]?\s*:\s*/i, "")
    .replace(/^for\s+enrollment\s+in\s+this\s+course,\s*students\s+must\s+(?:have\s+)?(?:completed|passed|taken)\s+/i, "")
    .replace(/\.$/, "")
    .trim();

  if (!cleaned || /^(none|nil|n\/a|-+)$/i.test(cleaned)) {
    return null;
  }

  // Collapse whitespace
  cleaned = cleaned.replace(/\s+/g, " ");
  const tokens = tokenizePrereq(cleaned);
  let pos = 0;

  function parseOr(): PrereqNode {
    const children: PrereqNode[] = [parseAnd()];
    while (pos < tokens.length && tokens[pos].kind === "or") {
      pos += 1;
      if (pos < tokens.length && tokens[pos].kind !== "rparen") {
        children.push(parseAnd());
      }
    }
    return children.length === 1 ? children[0] : { type: "anyOf", children };
  }

  function parseAnd(): PrereqNode {
    const children: PrereqNode[] = [parsePrimary()];
    while (pos < tokens.length && tokens[pos].kind === "and") {
      pos += 1;
      if (pos < tokens.length && tokens[pos].kind !== "rparen" && tokens[pos].kind !== "or") {
        children.push(parsePrimary());
      }
    }
    return children.length === 1 ? children[0] : { type: "allOf", children };
  }

  function parsePrimary(): PrereqNode {
    const tok = tokens[pos];
    if (!tok) return { type: "unparsed", raw: cleaned };
    if (tok.kind === "lparen") {
      pos += 1;
      const inner = parseOr();
      if (tokens[pos]?.kind === "rparen") pos += 1;
      return inner;
    }
    if (tok.kind === "course" && (!tokens[pos + 1] || tokens[pos + 1].kind !== "word")) {
      pos += 1;
      return { type: "course", code: tok.code };
    }
    const words: string[] = [];
    while (pos < tokens.length) {
      const cur = tokens[pos];
      if (cur.kind === "and" || cur.kind === "or" || cur.kind === "rparen") break;
      if (cur.kind === "course") words.push(cur.code);
      else if (cur.kind === "word") words.push(cur.text);
      else if (cur.kind === "lparen") words.push("(");
      pos += 1;
    }
    const rawChunk = words.join(" ").trim();
    return { type: "unparsed", raw: rawChunk || cleaned };
  }

  const ast = parseOr();
  if (pos < tokens.length) {
    return { type: "unparsed", raw: cleaned };
  }
  return ast;
}

export function hasUnparsedNode(node: PrereqNode | null): boolean {
  if (!node) return false;
  if (node.type === "unparsed") return true;
  if (node.type === "course") return false;
  return node.children.some(hasUnparsedNode);
}

export function extractUnparsedText(node: PrereqNode | null): string[] {
  if (!node) return [];
  if (node.type === "unparsed") return [node.raw];
  if (node.type === "course") return [];
  return node.children.flatMap(extractUnparsedText);
}

export function evaluatePrereqNode(
  node: PrereqNode | null,
  completedSet: Set<string>,
): { ok: boolean; missing: string[]; manualCheck: string[] } {
  if (!node) return { ok: true, missing: [], manualCheck: [] };
  if (node.type === "course") {
    return completedSet.has(node.code)
      ? { ok: true, missing: [], manualCheck: [] }
      : { ok: false, missing: [node.code], manualCheck: [] };
  }
  if (node.type === "unparsed") {
    return { ok: true, missing: [], manualCheck: [node.raw] };
  }
  if (node.type === "allOf") {
    const parts = node.children.map((c) => evaluatePrereqNode(c, completedSet));
    return {
      ok: parts.every((p) => p.ok),
      missing: [...new Set(parts.flatMap((p) => p.missing))],
      manualCheck: [...new Set(parts.flatMap((p) => p.manualCheck))],
    };
  }
  // anyOf: satisfied immediately if any structured branch is completely satisfied
  const parts = node.children.map((c, idx) => ({
    eval: evaluatePrereqNode(c, completedSet),
    isStructured: node.children[idx].type !== "unparsed",
  }));
  const cleanPass = parts.some((p) => p.isStructured && p.eval.ok && p.eval.manualCheck.length === 0);
  if (cleanPass) {
    return { ok: true, missing: [], manualCheck: [] };
  }
  const missingCourses = parts
    .filter((p) => p.isStructured && p.eval.missing.length)
    .flatMap((p) => p.eval.missing);
  const manual = parts.flatMap((p) => p.eval.manualCheck);
  return {
    ok: missingCourses.length === 0 && manual.length > 0,
    missing: missingCourses.length ? [missingCourses.join(" or ")] : [],
    manualCheck: [...new Set(manual)],
  };
}

export function parseSectionLabel(raw: string): { section: string; component: string; classNbr: string } {
  const m = raw.trim().match(/^([A-Z0-9-]+?)(?:-([A-Z]+))?\s*\((\d+)\)$/);
  if (!m) {
    return { section: raw.trim().slice(0, 12) || "A", component: "LEC", classNbr: "0000" };
  }
  return {
    section: m[1].replace(/^-/, "") || "A",
    component: m[2] || "LEC",
    classNbr: m[3],
  };
}

const DAY_TOKENS: Record<string, Weekday> = {
  MO: "MON",
  MON: "MON",
  TU: "TUE",
  TUE: "TUE",
  WE: "WED",
  WED: "WED",
  TH: "THU",
  THU: "THU",
  FR: "FRI",
  FRI: "FRI",
};

function parseClockMinutes(clock: string, ampm?: string): number {
  const [hStr, mStr] = clock.split(":");
  let h = Number(hStr);
  const m = Number(mStr);
  const upper = ampm?.toUpperCase();
  if (upper === "PM" && h < 12) h += 12;
  if (upper === "AM" && h === 12) h = 0;
  return h * 60 + m;
}

export function parseMeetingTime(raw: string, fallbackRoom = "TBA"): Meeting[] {
  const m = raw
    .trim()
    .match(/^([A-Za-z/,]+)\s+(\d{1,2}:\d{2})\s*(AM|PM)?\s*[-–]\s*(\d{1,2}:\d{2})\s*(AM|PM)?(?:\s*@\s*(.+))?$/i);
  if (!m) return [];
  const dayChunk = m[1];
  const dayMatches = dayChunk.toUpperCase().match(/(MON|TUE|WED|THU|FRI|MO|TU|WE|TH|FR)/g) ?? [];
  const days = [...new Set(dayMatches.map((d) => DAY_TOKENS[d]).filter(Boolean))];
  if (!days.length) return [];

  const endMeridiem = m[5];
  const startMeridiem = m[3] || endMeridiem;
  const startMin = parseClockMinutes(m[2], startMeridiem);
  const endMin = parseClockMinutes(m[4], endMeridiem);
  const room = (m[6] || fallbackRoom).trim();

  return days.map((day) => ({ day, startMin, endMin, room }));
}

const SnapshotMeeting = z.object({
  day: z.enum(["MON", "TUE", "WED", "THU", "FRI"]).optional(),
  startMin: z.number().int().min(420).max(1320).optional(),
  endMin: z.number().int().min(450).max(1380).optional(),
  room: z.string().optional(),
  time: z.string().optional(),
});

const SnapshotSection = z.object({
  label: z.string().min(1),
  instructor: z.string().default("Staff"),
  meetings: z.array(SnapshotMeeting).min(1),
});

const SnapshotCourse = z.object({
  code: z.string().regex(/^[A-Z]{4}\d{4}$/),
  title: z.string().min(1),
  units: z.number().int().min(1).max(9).default(3),
  category: z.enum(["foundation", "major_core", "major_elective", "university_core"]).default("major_elective"),
  enrollment_requirement: z.string().optional().default(""),
  sections: z.array(SnapshotSection).min(1),
});

export const EagleZhenSnapshotV3 = z.object({
  schema_version: z.literal(3),
  commit_sha: z.string().optional(),
  _scraped_at: z.string().optional(),
  courses: z.array(SnapshotCourse).min(1),
});

function flattenPrereqRule(node: PrereqNode | null): CatalogCourse["prereqs"] | undefined {
  if (!node) return undefined;
  if (node.type === "course") return { type: "allOf", courses: [node.code] };
  if (node.type === "unparsed") return undefined;
  const directCourses = node.children
    .filter((c): c is { type: "course"; code: string } => c.type === "course")
    .map((c) => c.code);
  if (!directCourses.length) return undefined;
  return { type: node.type === "anyOf" ? "anyOf" : "allOf", courses: directCourses };
}

export function parseCatalogSnapshot(rawJson: unknown): {
  courses: CatalogCourse[];
  prereqTrees: Record<string, PrereqNode | null>;
  unparsedNotes: Record<string, string[]>;
  coverage: { totalWithPrereqs: number; cleanParsed: number; pct: number };
  scrapedAt: string | null;
} {
  const parsed = EagleZhenSnapshotV3.parse(rawJson);
  const prereqTrees: Record<string, PrereqNode | null> = {};
  const unparsedNotes: Record<string, string[]> = {};
  let totalWithPrereqs = 0;
  let cleanParsed = 0;

  const courses: CatalogCourse[] = parsed.courses.map((item) => {
    const ast = parsePrerequisiteText(item.enrollment_requirement || "");
    prereqTrees[item.code] = ast;
    if (ast !== null) {
      totalWithPrereqs += 1;
      const unparsed = extractUnparsedText(ast);
      if (unparsed.length) unparsedNotes[item.code] = unparsed;
      else cleanParsed += 1;
    }

    const sections: CourseSection[] = item.sections.map((sec) => {
      const { section, classNbr } = parseSectionLabel(sec.label);
      const meetings: Meeting[] = sec.meetings.flatMap((mtg) => {
        if (mtg.time) return parseMeetingTime(mtg.time, mtg.room || "TBA");
        if (mtg.day && mtg.startMin !== undefined && mtg.endMin !== undefined) {
          return [{ day: mtg.day, startMin: mtg.startMin, endMin: mtg.endMin, room: mtg.room || "TBA" }];
        }
        return [];
      });
      return {
        section,
        classNbr,
        instructor: sec.instructor,
        meetings,
      };
    });

    return {
      code: item.code,
      title: item.title,
      units: item.units,
      category: item.category,
      prereqs: flattenPrereqRule(ast),
      sections,
    };
  });

  const pct = totalWithPrereqs === 0 ? 100 : Math.round((cleanParsed / totalWithPrereqs) * 100);
  return {
    courses,
    prereqTrees,
    unparsedNotes,
    coverage: { totalWithPrereqs, cleanParsed, pct },
    scrapedAt: parsed._scraped_at ?? null,
  };
}
