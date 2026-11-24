import type { Catalog, VerifiedText } from "./types.ts";

export function redact(text: string, identifiers: readonly string[] = []) {
  let safe = text.normalize("NFKC");
  for (const identifier of [...identifiers].sort((a, b) => b.length - a.length)) {
    const value = identifier.trim().normalize("NFKC");
    if (value.length < 2) continue;
    const escaped = value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    safe = safe.replace(new RegExp(escaped, "giu"), "[redacted]");
  }
  return safe
    .replace(/[\p{L}\p{N}._%+-]+@[\p{L}\p{N}.-]+\.[\p{L}]{2,}/gu, "[redacted]")
    .replace(/\b[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\b/gi, "[redacted]")
    .replace(/\b[A-Z]{1,2}[ -]?\d{3}[ -]?\d{3}\s*(?:\([0-9A]\)|[0-9A]\b)/gi, "[redacted]")
    .replace(/(?<![\p{L}\p{N}])\d{4}[ -]\d{3}[ -]\d{3}(?![\p{L}\p{N}])/gu, "[redacted]")
    .replace(
      /(?:\b(?:student\s*(?:id|number)|sid|cuhk\s*id)|學號|学号)\s*[:#=]?\s*[a-z]*[0-9][a-z0-9-]{3,}\b/giu,
      "[redacted]",
    )
    .replace(
      /(?<![\p{L}\p{N}])(?:(?:\+?852|\(852\))[ -]?)?[2-9]\d{3}[ -]?\d{4}(?!\d)/gu,
      "[redacted]",
    )
    .replace(/(?<!\d)\d{8,}(?!\d)/g, "[redacted]");
}

export async function verifyCourseText(
  input: string,
  snapshot: string,
  catalog: Catalog,
  signal: AbortSignal,
): Promise<VerifiedText> {
  // Keep offsets in the actual text sent to the UI. Match optional separators and suffixes.
  const text = input.normalize("NFKC");
  const pattern =
    /(?<![\p{L}\p{N}_])([a-z][a-z0-9_]{1,15}?)([\s\u200B-\u200D\u2010-\u2014-]*)(\d{4}[a-z]?|EXEMPT)(?![\p{L}\p{N}_])/giu;
  const proseWord =
    /^(in|from|for|by|during|since|until|before|after|on|through|the|year|term|intake|of|and|or|is|was|may|june)$/i;
  const candidates = [...text.matchAll(pattern)].map((match) => ({
    code: (match[1] + match[3]).toUpperCase(),
    start: match.index,
    end: match.index + match[0].length,
    separated: Boolean(match[2]),
    subject: match[1],
    number: match[3],
  }));
  const codes = [...new Set(candidates.map(({ code }) => code))];
  const known = new Set<string>();
  for (let start = 0; start < codes.length; start += 40) {
    const courses = await catalog.courses(
      snapshot,
      { codes: codes.slice(start, start + 40) },
      signal,
    );
    for (const { code } of courses) known.add(code);
  }
  const checked = candidates.map(({ code, start, end, separated, subject, number }) => {
    const exists = known.has(code);
    // Avoid marking ordinary prose such as "in 2026" as an invented reference.
    const prose = separated && proseWord.test(subject);
    const ordinaryText =
      separated && ((prose && /^(19|20)\d{2}$/.test(number)) || /^EXEMPT$/i.test(number));
    const possibleTerm =
      !exists &&
      !ordinaryText &&
      /^\d{4}$/.test(number) &&
      (prose || /^terms?$/i.test(subject));
    return {
      reference: { code, start, end, known: exists },
      ordinaryText,
      possibleTerm: possibleTerm ? number : undefined,
    };
  });
  const termCandidates = [...new Set(checked.flatMap(({ possibleTerm }) => possibleTerm ?? []))];
  const terms = new Set(
    termCandidates.length ? await catalog.termCodes(snapshot, termCandidates, signal) : [],
  );
  const references = checked.flatMap(({ reference, ordinaryText, possibleTerm }) =>
    !reference.known && (ordinaryText || (possibleTerm && terms.has(possibleTerm)))
      ? []
      : [reference],
  );
  return {
    text,
    references,
    unknownCodes: [...new Set(references.filter(({ known }) => !known).map(({ code }) => code))],
  };
}
