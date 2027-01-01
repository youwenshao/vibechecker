import { z } from "zod";
import { SignalId } from "@vibechecker/contracts";

export const CoachFocus = z.enum(["clarity", "cadence", "voice", "specificity"]);
export type CoachFocus = z.infer<typeof CoachFocus>;

export const CoachIssueCategory = z.enum([
  "cadence",
  "cliche",
  "abstraction",
  "hedging",
  "transition",
  "specificity",
]);
export type CoachIssueCategory = z.infer<typeof CoachIssueCategory>;

export const CoachIssue = z.strictObject({
  category: CoachIssueCategory,
  label: z.string().min(1).max(80),
  quote: z.string().min(1).max(280),
  why: z.string().min(1).max(320),
  suggestion: z.string().min(1).max(320),
});
export type CoachIssue = z.infer<typeof CoachIssue>;

export const CoachRewrite = z.strictObject({
  angle: z.string().min(1).max(80),
  text: z.string().min(1).max(4000),
  rationale: z.string().min(1).max(320),
});
export type CoachRewrite = z.infer<typeof CoachRewrite>;

export const CoachResponse = z.strictObject({
  summary: z.string().min(1).max(500),
  issues: z.array(CoachIssue).max(6),
  rewrites: z.array(CoachRewrite).min(1).max(3),
  authorPrompt: z.string().min(1).max(400),
  model: z.string().min(1).max(120),
});
export type CoachResponse = z.infer<typeof CoachResponse>;

export const CoachRequest = z.strictObject({
  mode: z.enum(["sentence", "passage"]),
  excerpt: z.string().trim().min(12).max(4000),
  context: z.string().trim().max(1200).optional(),
  signals: z.array(SignalId).max(8).default([]),
  band: z.enum(["low", "mixed", "high"]).optional(),
  focus: CoachFocus.default("clarity"),
  locale: z.enum(["en", "zh-HK"]).default("en"),
});
export type CoachRequestInput = z.infer<typeof CoachRequest>;

export class LlmError extends Error {
  constructor(public readonly code: "unconfigured" | "upstream" | "invalid_output") {
    super(code);
  }
}

export function resolveLlmConfig(surface: "coach" | "spaceship") {
  const apiKey = process.env.DEEPSEEK_API_KEY || process.env.LLM_API_KEY || "";
  if (!apiKey) throw new LlmError("unconfigured");
  const baseUrl = (process.env.LLM_BASE_URL || "https://api.deepseek.com/v1").replace(/\/+$/, "");
  const model =
    surface === "coach"
      ? process.env.LLM_COACH_MODEL || process.env.LLM_MODEL || "deepseek-chat"
      : process.env.LLM_SPACESHIP_MODEL || process.env.LLM_MODEL || "deepseek-chat";
  return { apiKey, baseUrl, model };
}

function extractJsonObject(raw: string): unknown {
  const trimmed = raw.trim();
  const fenced = trimmed.match(/^```(?:json)?\s*([\s\S]*?)\s*```$/i);
  const candidate = fenced ? fenced[1].trim() : trimmed;
  try {
    return JSON.parse(candidate);
  } catch {
    const start = candidate.indexOf("{");
    const end = candidate.lastIndexOf("}");
    if (start >= 0 && end > start) {
      return JSON.parse(candidate.slice(start, end + 1));
    }
    throw new LlmError("invalid_output");
  }
}

export function parseCoachPayload(rawContent: string, model: string): CoachResponse {
  try {
    const parsed = extractJsonObject(rawContent);
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
      throw new LlmError("invalid_output");
    }
    return CoachResponse.parse({ ...parsed, model });
  } catch (err) {
    if (err instanceof LlmError) throw err;
    throw new LlmError("invalid_output");
  }
}

const focusGuidance: Record<CoachFocus, string> = {
  clarity: "Prioritize plain syntax, subject-verb directness, and removing filler clauses.",
  cadence: "Prioritize breaking metronomic sentence rhythm and varying clause length naturally.",
  voice: "Prioritize replacing impersonal passive framing with accountable academic voice.",
  specificity: "Prioritize replacing vague abstractions with concrete mechanisms, nouns, and scope.",
};

export async function requestRhetoricalCoach(
  input: CoachRequestInput,
  signal?: AbortSignal,
): Promise<CoachResponse> {
  const { apiKey, baseUrl, model } = resolveLlmConfig("coach");
  const langRule =
    input.locale === "zh-HK"
      ? "Write summary, issue labels, why, suggestions, rewrite angles/rationales, and authorPrompt in natural Traditional Chinese (Hong Kong), while keeping the actual `quote` snippets and revision `rewrites[].text` in English."
      : "Write all fields in crisp, plain academic English.";

  const systemPrompt = [
    "You are VibeChecker's Rhetorical Linter & Revision Coach for university writers.",
    "You are an academic writing editor—NOT an AI-detector bypasser or humanizer. Never mention beating detectors.",
    "Diagnose mechanical cadence, cliched framing, vague abstractions, excessive hedging, or stock transitions in the submitted English excerpt.",
    `Coaching focus (${input.focus}): ${focusGuidance[input.focus]}`,
    langRule,
    "Return valid JSON only matching this exact shape:",
    '{"summary":string,"issues":[{"category":"cadence"|"cliche"|"abstraction"|"hedging"|"transition"|"specificity","label":string,"quote":string,"why":string,"suggestion":string}],"rewrites":[{"angle":string,"text":string,"rationale":string}],"authorPrompt":string}',
    "Constraints: include 1 to 5 concrete issues referencing short exact quotes from the excerpt; provide 2 to 3 distinct voice-preserving English revision options; end with 1 `authorPrompt` asking the student to supply their own example, data point, or course nuance.",
  ].join("\n");

  const userPayload = JSON.stringify({
    scope: input.mode,
    detectorBand: input.band ?? null,
    flaggedSignals: input.signals,
    focus: input.focus,
    context: input.context ?? null,
    excerpt: input.excerpt,
  });

  const timeout = AbortSignal.timeout(25_000);
  const combinedSignal = signal ? AbortSignal.any([signal, timeout]) : timeout;

  let res: Response;
  try {
    res = await fetch(`${baseUrl}/chat/completions`, {
      method: "POST",
      headers: {
        authorization: `Bearer ${apiKey}`,
        "content-type": "application/json",
      },
      body: JSON.stringify({
        model,
        temperature: 0.35,
        max_tokens: 950,
        response_format: { type: "json_object" },
        messages: [
          { role: "system", content: systemPrompt },
          { role: "user", content: userPayload },
        ],
      }),
      cache: "no-store",
      redirect: "error",
      signal: combinedSignal,
    });
  } catch {
    throw new LlmError("upstream");
  }

  if (!res.ok) throw new LlmError("upstream");

  let body: { choices?: { message?: { content?: string | null } }[] };
  try {
    body = await res.json();
  } catch {
    throw new LlmError("invalid_output");
  }

  const content = body?.choices?.[0]?.message?.content;
  if (typeof content !== "string" || !content.trim()) {
    throw new LlmError("invalid_output");
  }
  return parseCoachPayload(content, model);
}

export const SpaceshipAxes = z.strictObject({
  register: z.number().int().min(0).max(100),
  evidence: z.number().int().min(0).max(100),
  conciseness: z.number().int().min(0).max(100),
  stance: z.number().int().min(0).max(100),
});
export type SpaceshipAxesInput = z.infer<typeof SpaceshipAxes>;

export const SpaceshipSentenceWeight = z.strictObject({
  index: z.number().int().min(1).max(60),
  text: z.string().trim().min(1).max(600),
  weight: z.number().int().min(0).max(10),
});

export const SpaceshipRequest = z.strictObject({
  draft: z.string().trim().min(20).max(6000),
  lockedPhrases: z.array(z.string().trim().min(1).max(80)).max(6).default([]),
  sentenceWeights: z.array(SpaceshipSentenceWeight).max(20).default([]),
  axes: SpaceshipAxes,
  directionNote: z.string().trim().max(240).optional(),
  locale: z.enum(["en", "zh-HK"]).default("en"),
});
export type SpaceshipRequestInput = z.infer<typeof SpaceshipRequest>;

export const SpaceshipBranch = z.strictObject({
  id: z.string().min(1).max(32),
  title: z.string().min(1).max(80),
  text: z.string().min(1).max(2400),
  move: z.string().min(1).max(320),
  lockedUsed: z.array(z.string().min(1).max(80)).max(6).default([]),
});
export type SpaceshipBranchItem = z.infer<typeof SpaceshipBranch>;

export const SpaceshipResponse = z.strictObject({
  branches: z.array(SpaceshipBranch).min(1).max(3),
  steeringSummary: z.string().min(1).max(400),
  model: z.string().min(1).max(120),
});
export type SpaceshipResponseData = z.infer<typeof SpaceshipResponse>;

export function parseSpaceshipPayload(rawContent: string, model: string): SpaceshipResponseData {
  try {
    const parsed = extractJsonObject(rawContent);
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
      throw new LlmError("invalid_output");
    }
    return SpaceshipResponse.parse({ ...parsed, model });
  } catch (err) {
    if (err instanceof LlmError) throw err;
    throw new LlmError("invalid_output");
  }
}

export async function requestSpaceshipBranches(
  input: SpaceshipRequestInput,
  signal?: AbortSignal,
): Promise<SpaceshipResponseData> {
  const { apiKey, baseUrl, model } = resolveLlmConfig("spaceship");
  const langRule =
    input.locale === "zh-HK"
      ? "Write branch titles, rhetorical `move` explanations, and `steeringSummary` in natural Traditional Chinese (Hong Kong), while keeping `branches[].text` continuations in English."
      : "Write all fields in crisp, clear academic English.";

  const systemPrompt = [
    "You are VibeChecker Spaceship, a guided academic writing co-pilot.",
    "Generate 3 distinct, natural English academic continuation branches (2 to 4 sentences each) that continue seamlessly from the end of `draft`.",
    "Never mention AI detection or evasion; offer genuine intellectual directions (e.g., causal mechanism, counter-example tension, empirical specificity).",
    "Honor the 0-100 steering axes: `register` (conversational->formal), `evidence` (conceptual->data-dense), `conciseness` (expanded->compressed), `stance` (exploratory->assertive).",
    "Anchor continuity on higher-weighted items in `sentenceWeights` (weight >= 7 = primary conceptual anchor; weight <= 2 = background only).",
    "Organically weave in `lockedPhrases` where they advance the argument, listing phrases actually used per branch in `lockedUsed`.",
    langRule,
    "Return valid JSON only matching this exact shape:",
    '{"steeringSummary":string,"branches":[{"id":string,"title":string,"text":string,"move":string,"lockedUsed":[string]}]}',
    "Provide 3 branches with short distinct titles (<= 6 words) and ids like b1, b2, b3.",
  ].join("\n");

  const userPayload = JSON.stringify({
    draft: input.draft,
    lockedPhrases: input.lockedPhrases,
    sentenceWeights: input.sentenceWeights,
    axes: input.axes,
    directionNote: input.directionNote || null,
  });

  const timeout = AbortSignal.timeout(25_000);
  const combinedSignal = signal ? AbortSignal.any([signal, timeout]) : timeout;

  let res: Response;
  try {
    res = await fetch(`${baseUrl}/chat/completions`, {
      method: "POST",
      headers: {
        authorization: `Bearer ${apiKey}`,
        "content-type": "application/json",
      },
      body: JSON.stringify({
        model,
        temperature: 0.65,
        max_tokens: 1100,
        response_format: { type: "json_object" },
        messages: [
          { role: "system", content: systemPrompt },
          { role: "user", content: userPayload },
        ],
      }),
      cache: "no-store",
      redirect: "error",
      signal: combinedSignal,
    });
  } catch {
    throw new LlmError("upstream");
  }

  if (!res.ok) throw new LlmError("upstream");

  let body: { choices?: { message?: { content?: string | null } }[] };
  try {
    body = await res.json();
  } catch {
    throw new LlmError("invalid_output");
  }

  const content = body?.choices?.[0]?.message?.content;
  if (typeof content !== "string" || !content.trim()) {
    throw new LlmError("invalid_output");
  }
  return parseSpaceshipPayload(content, model);
}

export const LectureStudioRequest = z.strictObject({
  courseCode: z.string().trim().max(32).default(""),
  transcript: z.string().trim().min(40).max(12000),
  glossaryTerms: z.array(z.string().trim().min(1).max(60)).max(20).default([]),
  locale: z.enum(["en", "zh-HK"]).default("en"),
});
export type LectureStudioRequestInput = z.infer<typeof LectureStudioRequest>;

export const LectureGlossaryItem = z.strictObject({
  term: z.string().min(1).max(80),
  zhTerm: z.string().min(1).max(80),
  definition: z.string().min(1).max(280),
});

export const StoryboardScene = z.strictObject({
  id: z.string().min(1).max(24),
  headline: z.string().min(1).max(90),
  visual: z.string().min(1).max(140),
  captionTop: z.string().min(1).max(70),
  captionBottom: z.string().min(1).max(70),
  narration: z.string().min(1).max(360),
  durationSec: z.number().int().min(4).max(25),
});

export const LectureStudioResponse = z.strictObject({
  title: z.string().min(1).max(120),
  summary: z.string().min(1).max(600),
  takeaways: z.array(z.string().min(1).max(260)).min(2).max(6),
  glossary: z.array(LectureGlossaryItem).min(1).max(8),
  storyboard: z.array(StoryboardScene).min(2).max(5),
  model: z.string().min(1).max(120),
});
export type LectureStudioData = z.infer<typeof LectureStudioResponse>;

export function parseLecturePayload(rawContent: string, model: string): LectureStudioData {
  try {
    const parsed = extractJsonObject(rawContent);
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
      throw new LlmError("invalid_output");
    }
    return LectureStudioResponse.parse({ ...parsed, model });
  } catch (err) {
    if (err instanceof LlmError) throw err;
    throw new LlmError("invalid_output");
  }
}

export async function requestLectureStudio(
  input: LectureStudioRequestInput,
  signal?: AbortSignal,
): Promise<LectureStudioData> {
  const { apiKey, baseUrl, model } = resolveLlmConfig("coach");
  const langRule =
    input.locale === "zh-HK"
      ? "Write `title`, `summary`, `takeaways`, `glossary[].definition`, `storyboard[].headline`, and `storyboard[].captionTop`/`captionBottom`/`narration` primarily in crisp Traditional Chinese (Hong Kong) alongside key English technical symbols, while keeping `glossary[].term` in English and `glossary[].zhTerm` in Traditional Chinese (Hong Kong)."
      : "Write clean academic English notes/storyboard while always translating each `glossary[].zhTerm` into accurate Traditional Chinese (Hong Kong).";

  const systemPrompt = [
    "You are VibeChecker Lecture Studio, an academic note-taking and 9:16 study storyboard assistant.",
    "Clean noisy accented-lecture phrasing into accurate study notes, extract bilingual technical glossary entries (prioritizing `glossaryTerms`), and generate a 3 to 4 scene vertical 9:16 study video storyboard.",
    langRule,
    "Return valid JSON only matching this exact shape:",
    '{"title":string,"summary":string,"takeaways":[string],"glossary":[{"term":string,"zhTerm":string,"definition":string}],"storyboard":[{"id":string,"headline":string,"visual":string,"captionTop":string,"captionBottom":string,"narration":string,"durationSec":number}]}',
    "Constraints: 2-6 takeaways, 1-8 bilingual glossary items, 3-4 storyboard scenes (durationSec between 5 and 20), concise uppercase `captionTop`/`captionBottom` under 65 chars, and a clean math/diagram `visual` expression.",
  ].join("\n");

  const userPayload = JSON.stringify({
    courseCode: input.courseCode || null,
    glossaryTerms: input.glossaryTerms,
    transcript: input.transcript,
  });

  const timeout = AbortSignal.timeout(25_000);
  const combinedSignal = signal ? AbortSignal.any([signal, timeout]) : timeout;

  let res: Response;
  try {
    res = await fetch(`${baseUrl}/chat/completions`, {
      method: "POST",
      headers: {
        authorization: `Bearer ${apiKey}`,
        "content-type": "application/json",
      },
      body: JSON.stringify({
        model,
        temperature: 0.35,
        max_tokens: 1300,
        response_format: { type: "json_object" },
        messages: [
          { role: "system", content: systemPrompt },
          { role: "user", content: userPayload },
        ],
      }),
      cache: "no-store",
      redirect: "error",
      signal: combinedSignal,
    });
  } catch {
    throw new LlmError("upstream");
  }

  if (!res.ok) throw new LlmError("upstream");

  let body: { choices?: { message?: { content?: string | null } }[] };
  try {
    body = await res.json();
  } catch {
    throw new LlmError("invalid_output");
  }

  const content = body?.choices?.[0]?.message?.content;
  if (typeof content !== "string" || !content.trim()) {
    throw new LlmError("invalid_output");
  }
  return parseLecturePayload(content, model);
}
