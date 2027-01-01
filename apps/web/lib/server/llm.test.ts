import { afterEach, describe, expect, it, vi } from "vitest";
import {
  LlmError,
  parseCoachPayload,
  parseLecturePayload,
  parseSpaceshipPayload,
  requestLectureStudio,
  requestRhetoricalCoach,
  requestSpaceshipBranches,
} from "./llm";

afterEach(() => {
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});

const validPayload = {
  summary: "Two openings lean on generic meta-commentary instead of stating the causal claim.",
  issues: [
    {
      category: "cliche",
      label: "Stock framing",
      quote: "In today's rapidly evolving world",
      why: "Signals templated setup rather than a course-specific thesis.",
      suggestion: "Open directly with the empirical mechanism or policy tension.",
    },
  ],
  rewrites: [
    {
      angle: "Direct causal claim",
      text: "Municipal bus electrification stalls when depot grid upgrades lag vehicle procurement.",
      rationale: "Replaces filler intro with a testable claim and concrete actors.",
    },
  ],
  authorPrompt: "Which specific city budget constraint or route study anchors this claim in your seminar?",
};

describe("stateless rhetorical coach LLM client", () => {
  it("parses raw and fenced JSON payloads", () => {
    const plain = parseCoachPayload(JSON.stringify(validPayload), "deepseek-chat");
    expect(plain.model).toBe("deepseek-chat");
    expect(plain.issues).toHaveLength(1);
    expect(plain.rewrites[0].angle).toBe("Direct causal claim");

    const fenced = parseCoachPayload(
      "```json\n" + JSON.stringify(validPayload) + "\n```",
      "deepseek-chat",
    );
    expect(fenced.summary).toBe(validPayload.summary);
  });

  it("throws LlmError(invalid_output) without leaking sensitive excerpt text", () => {
    const secret = "UNIQUE-STUDENT-DRAFT-TOKEN";
    let caught: unknown;
    try {
      parseCoachPayload(`Not valid JSON mentioning ${secret}`, "deepseek-chat");
    } catch (err) {
      caught = err;
    }
    expect(caught).toBeInstanceOf(LlmError);
    expect((caught as LlmError).code).toBe("invalid_output");
    expect((caught as Error).message).not.toContain(secret);
  });

  it("throws LlmError(unconfigured) when API keys are absent", async () => {
    vi.stubEnv("DEEPSEEK_API_KEY", "");
    vi.stubEnv("LLM_API_KEY", "");
    await expect(
      requestRhetoricalCoach({
        mode: "sentence",
        excerpt: "This sentence is long enough for the schema test.",
        signals: ["e3"],
        focus: "clarity",
        locale: "en",
      }),
    ).rejects.toMatchObject({ code: "unconfigured" });
  });

  it("posts to chat/completions with bearer auth and validates response", async () => {
    vi.stubEnv("DEEPSEEK_API_KEY", "test-key-123");
    vi.stubEnv("LLM_BASE_URL", "https://llm.example.test/v1/");
    vi.stubEnv("LLM_COACH_MODEL", "deepseek-chat");

    const fetchMock = vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({
          choices: [{ message: { content: JSON.stringify(validPayload) } }],
        }),
        { status: 200, headers: { "content-type": "application/json" } },
      ),
    );
    vi.stubGlobal("fetch", fetchMock);

    const out = await requestRhetoricalCoach({
      mode: "passage",
      excerpt: "In today's rapidly evolving world, policy matters.",
      signals: ["e3", "e4"],
      band: "mixed",
      focus: "specificity",
      locale: "en",
    });

    expect(out.model).toBe("deepseek-chat");
    expect(out.issues[0].category).toBe("cliche");
    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("https://llm.example.test/v1/chat/completions");
    expect(init.method).toBe("POST");
    expect((init.headers as Record<string, string>).authorization).toBe("Bearer test-key-123");
  });
});

const validSpaceshipPayload = {
  steeringSummary: "Steered toward formal evidence with municipal grid anchoring.",
  branches: [
    {
      id: "b1",
      title: "Causal mechanism",
      text: "Without coordinated feeder upgrades at the municipal grid level, depot chargers throttle during evening peaks.",
      move: "Grounds epistemic friction in distribution infrastructure.",
      lockedUsed: ["epistemic friction"],
    },
    {
      id: "b2",
      title: "Counter-example check",
      text: "Conversely, pilot corridors that split battery charging across off-peak windows maintained full express headways.",
      move: "Tests an empirical boundary condition.",
      lockedUsed: [],
    },
    {
      id: "b3",
      title: "Policy audit frame",
      text: "Publishing substation headroom alongside fleet counts forces procurement officers to confront epistemic friction early.",
      move: "Connects institutional transparency directly to planning practice.",
      lockedUsed: ["epistemic friction"],
    },
  ],
};

describe("stateless Spaceship guided writing LLM client", () => {
  it("parses fenced Spaceship payloads and protects draft privacy on error", () => {
    const fenced = parseSpaceshipPayload(
      "```json\n" + JSON.stringify(validSpaceshipPayload) + "\n```",
      "deepseek-reasoner",
    );
    expect(fenced.model).toBe("deepseek-reasoner");
    expect(fenced.branches).toHaveLength(3);

    const secret = "PRIVATE-DRAFT-EXCERPT-123";
    expect(() => parseSpaceshipPayload(`broken ${secret}`, "deepseek-chat")).toThrowError(LlmError);
    try {
      parseSpaceshipPayload(`broken ${secret}`, "deepseek-chat");
    } catch (err) {
      expect((err as Error).message).not.toContain(secret);
    }
  });

  it("posts to chat/completions using LLM_SPACESHIP_MODEL and validates 3 branches", async () => {
    vi.stubEnv("DEEPSEEK_API_KEY", "ship-key-999");
    vi.stubEnv("LLM_BASE_URL", "https://ship.example.test/v1");
    vi.stubEnv("LLM_SPACESHIP_MODEL", "deepseek-chat");

    const fetchMock = vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({
          choices: [{ message: { content: JSON.stringify(validSpaceshipPayload) } }],
        }),
        { status: 200, headers: { "content-type": "application/json" } },
      ),
    );
    vi.stubGlobal("fetch", fetchMock);

    const out = await requestSpaceshipBranches({
      draft: "Automated rewriters polish away surface tells, yet leave behind a void of reasoning.",
      lockedPhrases: ["epistemic friction"],
      sentenceWeights: [{ index: 1, text: "Automated rewriters polish away surface tells.", weight: 8 }],
      axes: { register: 75, evidence: 70, conciseness: 60, stance: 80 },
      locale: "en",
    });

    expect(out.branches).toHaveLength(3);
    expect(out.model).toBe("deepseek-chat");
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("https://ship.example.test/v1/chat/completions");
    expect((init.headers as Record<string, string>).authorization).toBe("Bearer ship-key-999");
  });
});

const validLecturePayload = {
  title: "CSCI3100 · Amortized Analysis & Potential Method",
  summary: "Cleans dynamic-table doubling proofs into concise exam takeaways and a 3-scene visual script.",
  takeaways: [
    "Aggregate method divides total T(n) cost over n operations.",
    "Potential function Φ(D_i) stores credit during cheap pushes to pay for O(n) table resizes.",
  ],
  glossary: [
    {
      term: "Amortized cost",
      zhTerm: "攤還成本",
      definition: "Average time per operation guaranteed across a worst-case sequence.",
    },
  ],
  storyboard: [
    {
      id: "s1",
      headline: "Doubling Trap",
      visual: "T(n) = n + 2^0 + 2^1 + ... + 2^k",
      captionTop: "WHY DOUBLING AN ARRAY",
      captionBottom: "STILL AVERAGES TO O(1)",
      narration: "Copying n elements hurts once, yet doubling delays the next resize exponentially.",
      durationSec: 10,
    },
    {
      id: "s2",
      headline: "Potential Bank",
      visual: "c_i^ = c_i + Φ(D_i) - Φ(D_{i-1})",
      captionTop: "PHI FUNCTIONS TRACK",
      captionBottom: "PREPAID RESIZE TOKENS",
      narration: "Each ordinary append deposits potential Φ so reallocation stays paid in full.",
      durationSec: 12,
    },
  ],
};

describe("stateless Lecture Studio LLM client", () => {
  it("parses fenced lecture payloads without leaking raw transcript text", () => {
    const out = parseLecturePayload(
      "```json\n" + JSON.stringify(validLecturePayload) + "\n```",
      "deepseek-chat",
    );
    expect(out.model).toBe("deepseek-chat");
    expect(out.storyboard).toHaveLength(2);

    const secret = "PRIVATE-LECTURE-TRANSCRIPT-99";
    expect(() => parseLecturePayload(`oops ${secret}`, "deepseek-chat")).toThrowError(LlmError);
    try {
      parseLecturePayload(`oops ${secret}`, "deepseek-chat");
    } catch (err) {
      expect((err as Error).message).not.toContain(secret);
    }
  });

  it("posts transcript to chat/completions and validates lecture studio response", async () => {
    vi.stubEnv("DEEPSEEK_API_KEY", "lec-key-777");
    vi.stubEnv("LLM_BASE_URL", "https://lec.example.test/v1");
    vi.stubEnv("LLM_COACH_MODEL", "deepseek-chat");

    const fetchMock = vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({
          choices: [{ message: { content: JSON.stringify(validLecturePayload) } }],
        }),
        { status: 200, headers: { "content-type": "application/json" } },
      ),
    );
    vi.stubGlobal("fetch", fetchMock);

    const out = await requestLectureStudio({
      courseCode: "CSCI3100",
      transcript: "So today we cover amortized analysis and dynamic table doubling over n operations.",
      glossaryTerms: ["Amortized cost"],
      locale: "en",
    });

    expect(out.takeaways).toHaveLength(2);
    expect(out.glossary[0].zhTerm).toBe("攤還成本");
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("https://lec.example.test/v1/chat/completions");
    expect((init.headers as Record<string, string>).authorization).toBe("Bearer lec-key-777");
  });
});
