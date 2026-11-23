import {
  courseCode,
  matchesCourse,
  matchesUnitRule,
  type RequirementSet,
  type Rule,
  type Source,
  type UnitRule,
  unitHundredths,
  visitRules,
} from "@vibechecker/cusis-requirements";

export type CourseCredit = { code: string; units: number; termCode?: string; estimated?: boolean };
export type AuditStatus = "satisfied" | "remaining" | "at-risk";
export type AuditItem = {
  id: string;
  title: string;
  source: Source;
  status: AuditStatus;
  reason?:
    | "planned-credit"
    | "manual-review"
    | "missing-term"
    | "overlapping-credit"
    | "search-limit";
  note?: string;
  credits: CourseCredit[];
  remainingUnits?: number;
  applied?: false;
  children: AuditItem[];
};
export type AuditReport = {
  status: AuditStatus;
  items: AuditItem[];
  draftRules: boolean;
  searchComplete: boolean;
};

type Credit = CourseCredit & { amount: number; bit: bigint; planned: boolean };
type Witness = { used: bigint; children?: Map<Rule, Witness> };
type Budget = { left: number; exhausted: boolean };
type Context = { credits: Credit[]; budget: Budget; programmes: ReadonlySet<string> };

function step(budget: Budget) {
  if (budget.left > 0) {
    budget.left--;
    return true;
  }
  budget.exhausted = true;
  return false;
}

function pool(rule: UnitRule, available: bigint, ctx: Context) {
  return ctx.credits.filter(
    (credit) =>
      (available & credit.bit) !== 0n && matchesUnitRule(credit.code, rule, ctx.programmes),
  );
}

function unitSelection(rule: UnitRule, credits: Credit[]) {
  const total = credits.reduce((sum, credit) => sum + credit.amount, 0);
  if (total < Math.round(rule.minUnits * 100) || credits.length < (rule.minCourses ?? 0))
    return false;
  if (
    rule.distinctTerms &&
    new Set(credits.flatMap((credit) => (credit.termCode ? [credit.termCode] : []))).size <
      rule.distinctTerms
  )
    return false;
  return (rule.buckets ?? []).every((bucket) => {
    const eligible = credits.filter(
      (credit) =>
        matchesCourse(credit.code, bucket.from) &&
        credit.amount >= Math.round((bucket.minCourseUnits ?? 0) * 100),
    );
    return (
      eligible.length >= (bucket.minCourses ?? 0) &&
      eligible.reduce((sum, credit) => sum + credit.amount, 0) >=
        Math.round((bucket.minUnits ?? 0) * 100)
    );
  });
}

function respectsCaps(rule: UnitRule, credits: readonly Credit[]) {
  return (rule.caps ?? []).every((cap) => {
    const eligible = credits.filter((credit) => matchesCourse(credit.code, cap.from));
    return (
      eligible.length <= (cap.maxCourses ?? Infinity) &&
      eligible.reduce((sum, credit) => sum + credit.amount, 0) <= Math.round(cap.maxUnits * 100)
    );
  });
}

function* unitProofs(rule: UnitRule, available: bigint, ctx: Context): Generator<Witness> {
  const candidates = pool(rule, available, ctx);
  const chosen: Credit[] = [];
  function* search(index: number, used: bigint): Generator<Witness> {
    if (!step(ctx.budget)) return;
    if (unitSelection(rule, chosen)) {
      yield { used };
      return;
    }
    if (index === candidates.length || !unitSelection(rule, chosen.concat(candidates.slice(index))))
      return;
    const credit = candidates[index]!;
    chosen.push(credit);
    if (respectsCaps(rule, chosen)) yield* search(index + 1, used | credit.bit);
    chosen.pop();
    if (!ctx.budget.exhausted) yield* search(index + 1, used);
  }
  yield* search(0, 0n);
}

function specificity(rule: Rule): number {
  if (rule.kind === "course") return 0;
  if (rule.kind === "equivalent") return rule.codes.length;
  if ("children" in rule) return Math.min(...rule.children.map(specificity)) + 1;
  return 1000;
}

function ordered(rules: readonly Rule[]) {
  return [...rules].sort((a, b) => specificity(a) - specificity(b));
}

function canMeet(rule: Rule, available: bigint, ctx: Context): boolean {
  switch (rule.kind) {
    case "manual":
      return false;
    case "course":
    case "equivalent": {
      const codes = rule.kind === "course" ? [rule.code] : rule.codes;
      return ctx.credits.some(
        (credit) => (available & credit.bit) !== 0n && codes.includes(credit.code),
      );
    }
    case "chooseUnits":
      return unitSelection(rule, pool(rule, available, ctx));
    case "allOf":
      return rule.children.every((child) => canMeet(child, available, ctx));
    case "anyOf":
      return rule.children.some((child) => canMeet(child, available, ctx));
  }
}

function* groupProofs(rules: readonly Rule[], available: bigint, ctx: Context): Generator<Witness> {
  if (rules.some((rule) => !canMeet(rule, available, ctx))) return;
  const sorted = ordered(rules);
  const children = new Map<Rule, Witness>();
  function* search(index: number, used: bigint): Generator<Witness> {
    if (!step(ctx.budget)) return;
    const child = sorted[index];
    if (!child) {
      yield { used, children: new Map(children) };
      return;
    }
    for (const witness of proofs(child, available & ~used, ctx)) {
      children.set(child, witness);
      yield* search(index + 1, used | witness.used);
      if (ctx.budget.exhausted) break;
    }
    children.delete(child);
  }
  yield* search(0, 0n);
}

function* proofs(rule: Rule, available: bigint, ctx: Context): Generator<Witness> {
  if (!step(ctx.budget)) return;
  switch (rule.kind) {
    case "manual":
      return;
    case "course":
    case "equivalent": {
      const codes = rule.kind === "course" ? [rule.code] : rule.codes;
      for (const credit of ctx.credits) {
        if ((credit.bit & available) !== 0n && codes.includes(credit.code))
          yield { used: credit.bit };
      }
      return;
    }
    case "chooseUnits":
      yield* unitProofs(rule, available, ctx);
      return;
    case "allOf":
      yield* groupProofs(rule.children, available, ctx);
      return;
    case "anyOf":
      for (const child of ordered(rule.children)) {
        for (const witness of proofs(child, available, ctx)) {
          yield { used: witness.used, children: new Map([[child, witness]]) };
        }
        if (ctx.budget.exhausted) return;
      }
  }
}

function visibleCredits(used: bigint, ctx: Context): CourseCredit[] {
  return ctx.credits
    .filter((credit) => (used & credit.bit) !== 0n)
    .map(({ code, units, termCode, estimated }) => ({ code, units, termCode, estimated }));
}

function partialUnits(rule: UnitRule, available: bigint, ctx: Context) {
  const eligible = pool(rule, available, ctx);
  let credited = eligible;
  if (!respectsCaps(rule, eligible)) {
    credited = [];
    let best = 0;
    const suffix = [0];
    for (const credit of [...eligible].reverse()) suffix.push(suffix.at(-1)! + credit.amount);
    const chosen: Credit[] = [];
    function choose(index: number, amount: number) {
      if (!step(ctx.budget)) return;
      if (amount > best) {
        best = amount;
        credited = [...chosen];
      }
      if (amount + suffix[eligible.length - index]! <= best) return;
      const credit = eligible[index]!;
      chosen.push(credit);
      if (respectsCaps(rule, chosen)) choose(index + 1, amount + credit.amount);
      chosen.pop();
      if (!ctx.budget.exhausted) choose(index + 1, amount);
    }
    choose(0, 0);
  }
  const missingTerm =
    rule.distinctTerms &&
    eligible.some((credit) => !credit.termCode) &&
    eligible.length >= rule.distinctTerms;
  return {
    used: credited.reduce((mask, credit) => mask | credit.bit, 0n),
    remainingUnits:
      Math.max(
        0,
        Math.round(rule.minUnits * 100) - credited.reduce((sum, credit) => sum + credit.amount, 0),
      ) / 100,
    missingTerm: Boolean(missingTerm),
  };
}

function groupStatus(items: readonly AuditItem[]): AuditStatus {
  if (items.every((item) => item.status === "satisfied")) return "satisfied";
  return items.some((item) => item.status === "at-risk") ? "at-risk" : "remaining";
}

function unused(item: AuditItem): AuditItem {
  return { ...item, applied: false, credits: [], children: item.children.map(unused) };
}

function inspect(
  rule: Rule,
  available: bigint,
  completed: bigint,
  ctx: Context,
  witness?: Witness,
): AuditItem {
  const base = { id: rule.id, title: rule.title, source: rule.source };
  if (rule.kind === "manual") {
    return {
      ...base,
      status: "at-risk",
      reason: "manual-review",
      note: rule.note,
      credits: [],
      children: [],
    };
  }
  const found =
    witness ??
    proofs(rule, available & completed, ctx).next().value ??
    proofs(rule, available, ctx).next().value;
  if (found) {
    const planned = (found.used & ~completed) !== 0n;
    const children =
      "children" in rule
        ? rule.children.map((child) => {
            const proof = found.children?.get(child);
            const item = inspect(
              child,
              rule.kind === "allOf" ? (proof?.used ?? 0n) : available,
              completed,
              ctx,
              proof,
            );
            return proof ? item : unused(item);
          })
        : [];
    return {
      ...base,
      status: planned ? "at-risk" : "satisfied",
      ...(planned ? { reason: "planned-credit" } : {}),
      credits: visibleCredits(found.used, ctx),
      children,
      ...(rule.kind === "chooseUnits" ? { remainingUnits: 0 } : {}),
    };
  }
  if ("children" in rule) {
    const children =
      rule.kind === "allOf"
        ? inspectGroup(rule.children, available, completed, ctx)
        : rule.children.map((child) => inspect(child, available, completed, ctx));
    const status = groupStatus(children);
    return {
      ...base,
      status: ctx.budget.exhausted || status === "satisfied" ? "at-risk" : status,
      ...(ctx.budget.exhausted
        ? { reason: "search-limit" }
        : status === "satisfied"
          ? { reason: "overlapping-credit" }
          : {}),
      credits: [],
      children: rule.kind === "anyOf" ? children.map(unused) : children,
    };
  }
  const partial = rule.kind === "chooseUnits" ? partialUnits(rule, available, ctx) : undefined;
  return {
    ...base,
    children: [],
    credits: partial ? visibleCredits(partial.used, ctx) : [],
    status: ctx.budget.exhausted || partial?.missingTerm ? "at-risk" : "remaining",
    ...(ctx.budget.exhausted
      ? { reason: "search-limit" }
      : partial?.missingTerm
        ? { reason: "missing-term" }
        : {}),
    ...(partial ? { remainingUnits: partial.remainingUnits } : {}),
  };
}

function inspectGroup(
  rules: readonly Rule[],
  available: bigint,
  completed: bigint,
  ctx: Context,
): AuditItem[] {
  const proof =
    groupProofs(rules, available & completed, ctx).next().value ??
    groupProofs(rules, available, ctx).next().value;
  if (proof) {
    return rules.map((rule) => {
      const witness = proof.children!.get(rule)!;
      return inspect(rule, witness.used, completed, ctx, witness);
    });
  }

  const items = new Map<Rule, AuditItem>();
  let remaining = available;
  for (const rule of ordered(rules)) {
    const item = inspect(rule, remaining, completed, ctx);
    if (
      remaining !== available &&
      item.status === "remaining" &&
      proofs(rule, available, ctx).next().value
    ) {
      item.status = "at-risk";
      item.reason = "overlapping-credit";
    }
    // Partially allocated subtrees also own the courses credited to their required children.
    function allocated(node: AuditItem): bigint {
      if (node.credits.length > 0) {
        return ctx.credits.reduce(
          (mask, credit) =>
            node.credits.some((entry) => entry.code === credit.code) ? mask | credit.bit : mask,
          0n,
        );
      }
      return node.children.reduce((mask, child) => mask | allocated(child), 0n);
    }
    remaining &= ~allocated(item);
    items.set(rule, item);
  }
  return rules.map((rule) => items.get(rule)!);
}

export function auditProgress(input: {
  requirements: readonly RequirementSet[];
  completed: readonly CourseCredit[];
  planned?: readonly CourseCredit[];
  searchLimit?: number;
}): AuditReport {
  const budget = { left: input.searchLimit ?? 70_000, exhausted: false };
  if (!Number.isSafeInteger(budget.left) || budget.left < 1)
    throw new Error("Invalid audit search limit");
  const byCode = new Map<string, Omit<Credit, "bit">>();
  function add(entry: CourseCredit, planned: boolean) {
    const code = courseCode.parse(entry.code);
    const amount = unitHundredths(entry.units);
    const existing = byCode.get(code);
    if (existing) {
      if (
        existing.planned === planned &&
        (existing.amount !== amount || existing.termCode !== entry.termCode)
      ) {
        throw new Error("Conflicting credits for " + code);
      }
      return;
    }
    byCode.set(code, { ...entry, code, amount, planned });
  }
  for (const entry of input.completed) add(entry, false);
  for (const entry of input.planned ?? []) add(entry, true);
  const credits = [...byCode.values()]
    .sort((a, b) => Number(a.planned) - Number(b.planned) || a.code.localeCompare(b.code, "en"))
    .map((entry, index) => ({ ...entry, bit: 1n << BigInt(index) }));
  const ctx = { credits, budget, programmes: new Set(input.requirements.map((set) => set.id)) };
  const available = (1n << BigInt(credits.length)) - 1n;
  const completed = credits.reduce(
    (mask, credit) => (credit.planned ? mask : mask | credit.bit),
    0n,
  );
  const roots = input.requirements.map((set) => set.requirements);
  const overlays = input.requirements.flatMap((set) => set.overlays ?? []);
  const items = [
    ...inspectGroup(roots, available, completed, ctx),
    ...overlays.map((rule) => inspect(rule, available, completed, ctx)),
  ];
  let draftRules = false;
  for (const rule of [...roots, ...overlays])
    visitRules(rule, (node) => {
      draftRules ||= node.verifiedBy === null;
    });
  const status = groupStatus(items);
  return {
    status: budget.exhausted && status === "satisfied" ? "at-risk" : status,
    items,
    draftRules,
    searchComplete: !budget.exhausted,
  };
}
