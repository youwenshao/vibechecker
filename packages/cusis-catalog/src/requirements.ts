export type Requirement =
  | { kind: "course"; code: string }
  | { kind: "and" | "or"; children: Requirement[] }
  | { kind: "equivalent"; codes: string[] }
  | {
      kind: "prerequisite" | "corequisite" | "prerequisiteOrCorequisite" | "exclusion";
      rule: Requirement;
    }
  | { kind: "programme"; name: string; allowed: boolean }
  | { kind: "unparsed"; text: string; status: "check manually" };

const unknown = (text: string): Requirement => ({
  kind: "unparsed",
  text,
  status: "check manually",
});

function join(kind: "and" | "or", children: Requirement[]): Requirement {
  return children.length === 1 ? children[0]! : { kind, children };
}

function courseExpression(text: string): Requirement {
  const tokens: string[] = [];
  const lex = /\s*(\(|\)|\/|,|\band\b|\bor\b|(?:[a-z]{2,5}\s*)?\d{4}[a-z]?(?![\p{L}\d]))/iuy;
  while (lex.lastIndex < text.length) {
    const token = lex.exec(text)?.[1];
    if (!token) return unknown(text);
    tokens.push(token);
    if (tokens.length > 256) return unknown(text);
  }

  let index = 0;
  let prefix = "";
  function courseCode() {
    const token = tokens[index];
    const match = token?.match(/^([A-Z]{2,5})?\s*(\d{4}[A-Z]?)$/i);
    if (!match) return null;
    if (match[1]) prefix = match[1].toUpperCase();
    if (!prefix) return null;
    index++;
    return prefix + match[2]!.toUpperCase();
  }

  function primary(depth: number): Requirement | null {
    if (tokens[index] === "(") {
      if (depth >= 16) return null;
      index++;
      prefix = "";
      const rule = list(depth + 1);
      if (tokens[index++] !== ")") return null;
      prefix = "";
      return rule;
    }
    const code = courseCode();
    if (!code) return null;
    const codes = [code];
    while (tokens[index] === "/") {
      index++;
      const alias = courseCode();
      if (!alias) return null;
      codes.push(alias);
    }
    return codes.length > 1 ? { kind: "equivalent", codes } : { kind: "course", code };
  }

  function list(depth: number): Requirement | null {
    const first = primary(depth);
    if (!first) return null;
    const children = [first];
    const connectors = new Set<string>();
    let connector = "";
    while (index < tokens.length && tokens[index] !== ")") {
      connector = tokens[index++]!.toLowerCase();
      if (connector !== "and" && connector !== "or" && connector !== ",") return null;
      if (connector === "," && /^(and|or)$/i.test(tokens[index] ?? "")) {
        connector = tokens[index++]!.toLowerCase();
      }
      connectors.add(connector);
      const child = primary(depth);
      if (!child) return null;
      children.push(child);
    }
    // Commas need a final stated connective. Mixed AND/OR needs explicit grouping.
    connectors.delete(",");
    if (children.length > 1 && (connectors.size !== 1 || connector === ",")) return null;
    return join(connectors.has("or") ? "or" : "and", children);
  }

  const rule = list(0);
  return rule && index === tokens.length ? rule : unknown(text);
}

const prerequisite =
  /^(pre[- ]?requisites?(?:\(s\))?(?:\s*\/\s*co[- ]?requisites?)?|co[- ]?requisites?(?:\(s\))?)\s*:\s*(.*)$/i;
const exclusion = /^(?:exclusions?\s*:\s*|not for students? who (?:have taken|took)\s+)(.*)$/i;
const programme =
  /^(?:not )?for (?:students in\s+(.+)|(.+?)\s+(?:majors?(?:\s+only)?|students?\s+only))$/i;

function parseClause(clause: string): Requirement {
  const pre = clause.match(prerequisite);
  if (pre) {
    const prefix = pre[1]!.toLowerCase();
    const kind = prefix.includes("/")
      ? "prerequisiteOrCorequisite"
      : prefix.startsWith("co")
        ? "corequisite"
        : "prerequisite";
    const body = pre[2]!.trim();
    const equivalent = body.match(
      /^(.*?)\s+(or (?:equivalent|exemption from (?:these|those) courses?))$/i,
    );
    const rule = equivalent
      ? join("or", [courseExpression(equivalent[1]!), unknown(equivalent[2]!)])
      : courseExpression(body);
    return rule.kind === "unparsed" ? unknown(clause) : { kind, rule };
  }
  const excluded = clause.match(exclusion);
  if (excluded) {
    const body = excluded[1]!.replace(/^any one of\s+/i, "");
    // “Exclusion: A and B” does not establish whether taking either one is enough to exclude.
    const rule = courseExpression(body);
    return rule.kind === "unparsed" || /\band\b/i.test(body)
      ? unknown(clause)
      : { kind: "exclusion", rule };
  }
  const restriction = clause.match(programme);
  if (restriction) {
    const names = (restriction[1] ?? restriction[2]!)
      .split(/\s+or\s+/i)
      .map((name) => name.replace(/^for students in\s+|\s+only$/gi, "").trim());
    if (
      names.every(
        (name) =>
          /^[\p{L}\d][\p{L}\d ./()&'’–-]*$/u.test(name) &&
          !/\b(?:approval|unless|consent|waived|college|year|above|grade|only|otherwise|also|and|but|who|with|without|must|except|eligible|including|male|female)\b/i.test(
            name,
          ),
      )
    ) {
      const allowed = !/^not /i.test(clause);
      if (allowed || names.length === 1) {
        return join(
          "or",
          names.map((name) => ({ kind: "programme", name, allowed })),
        );
      }
    }
  }
  return unknown(clause);
}

export function parseRequirement(raw?: string): Requirement | null {
  const text = raw?.trim();
  if (!text || /^[-–—]+$/.test(text)) return null;
  const clauses = text
    .replace(/;\s*or\s+(?=for students in)/gi, " or ")
    .replace(/(^|[;.\n]\s*)\d+\.\s*/g, "$1")
    .replace(/((?:pre[- ]?requisite|co[- ]?requisite)(?:s|\(s\))?\s*:)\s*\n\s*/gi, "$1 ")
    .split(/;|\r?\n|\.(?=\s+(?:[A-Z][a-z]|[A-Z]{2,}\s))/)
    .map((clause) => clause.trim().replace(/\.$/, ""))
    .filter(Boolean);
  return clauses.length ? join("and", clauses.map(parseClause)) : unknown(text);
}

export function hasUnparsedRequirement(rule: Requirement): boolean {
  if (rule.kind === "unparsed") return true;
  if ("children" in rule) return rule.children.some(hasUnparsedRequirement);
  return "rule" in rule && hasUnparsedRequirement(rule.rule);
}

export function hasParsedRequirement(rule: Requirement): boolean {
  if (rule.kind === "unparsed") return false;
  if ("children" in rule) return rule.children.some(hasParsedRequirement);
  return !("rule" in rule) || hasParsedRequirement(rule.rule);
}
