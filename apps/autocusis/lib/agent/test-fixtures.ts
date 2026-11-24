import { randomUUID } from "node:crypto";
import { MockLanguageModelV3 } from "ai/test";
import {
  course,
  offering,
  prereq,
  section,
} from "../../../../packages/cusis-solver/src/test-fixtures.ts";
import { turnReservation } from "./deepseek.ts";
import { createTurnRunner, type RunnerDependencies } from "./runner.ts";
import type {
  Catalog,
  Constraints,
  Conversation,
  Profile,
  Proposal,
  Receipt,
  TurnEvent,
  TurnStore,
} from "./types.ts";

export const owner = "f634c029-7825-4cb9-8560-47609f001017";
export const origin = "https://planner.example.test";
export const snapshot = "f6e65788-694e-473c-b9eb-083a9eea0985";
export const profile: Profile = {
  programme: "csci",
  intake: "2026-27",
  college: "new-asia",
  completed: [{ code: "CSCI1130", units: 3, termCode: "2510" }],
};
export const constraints: Constraints = {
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
export const publishedTerm = { code: "2610", academicYear: 2026, session: "term1" } as const;
export const courseFixtures = [
  course("CSCI1130", [offering("2510", [section("100", 540)], 2025)]),
  course(
    "CSCI2100",
    [offering("2610", [section("101", 600), section("102", 800)])],
    prereq("CSCI1130"),
  ),
  course("CSCI3000", [offering("2610", [section("201", 600)])]),
  course("CHLL1001A", [offering("2610", [section("301", 900)])]),
];
export const fixtureCatalog: Catalog = {
  async search(id, query) {
    if (id !== snapshot) throw new Error("Unexpected snapshot");
    return courseFixtures.filter((item) =>
      item.code.includes(query.toUpperCase().replace(/\s/g, "")),
    );
  },
  async termCodes(id, codes) {
    if (id !== snapshot) throw new Error("Unexpected snapshot");
    const terms = new Set(
      courseFixtures.flatMap(({ offerings }) => offerings.map(({ termCode }) => termCode)),
    );
    return codes.filter((code) => terms.has(code));
  },
  async courses(id, { codes, terms }) {
    if (id !== snapshot) throw new Error("Unexpected snapshot");
    return courseFixtures
      .filter((item) => !codes || codes.includes(item.code))
      .map((item) => ({
        ...item,
        offerings: item.offerings.filter(({ termCode }) => !terms || terms.includes(termCode)),
      }));
  },
};

type Stream = Awaited<ReturnType<MockLanguageModelV3["doStream"]>>["stream"];
type Part = Stream extends ReadableStream<infer T> ? T : never;
const usage = {
  inputTokens: { total: 100, noCache: 100, cacheRead: undefined, cacheWrite: undefined },
  outputTokens: { total: 20, text: 20, reasoning: undefined },
};
export function answer(...deltas: string[]): Part[] {
  return [
    { type: "text-start", id: "text" },
    ...deltas.map((delta) => ({ type: "text-delta" as const, id: "text", delta })),
    { type: "text-end", id: "text" },
    { type: "finish", finishReason: { unified: "stop", raw: "stop" }, usage },
  ] satisfies Part[];
}
export function calls(...tools: { name: string; args: unknown }[]) {
  return [
    ...tools.map(({ name, args }, index) => ({
      type: "tool-call" as const,
      toolCallId: `call-${randomUUID()}-${index}`,
      toolName: name,
      input: typeof args === "string" ? args : JSON.stringify(args),
    })),
    { type: "finish", finishReason: { unified: "tool-calls", raw: "tool_calls" }, usage },
  ] satisfies Part[];
}
export function modelFor(...steps: Part[][]) {
  return new MockLanguageModelV3({
    doStream: steps.map((chunks) => ({
      stream: new ReadableStream<Part>({
        start(controller) {
          for (const chunk of chunks) controller.enqueue(chunk);
          controller.close();
        },
      }),
    })),
  });
}

export function harness(
  model: RunnerDependencies["model"],
  overrides: Partial<RunnerDependencies> = {},
  initialProfile: Profile | null = profile,
) {
  const conversation: Conversation = {
    id: randomUUID(),
    request: new Request(`${origin}/turn`, { method: "POST", headers: { origin } }),
  };
  const input = {
    requestId: randomUUID(),
    text: "Help me with CUHK planning.",
    turnstileToken: "fixture-token",
  };
  const turnId = randomUUID();
  const lease = randomUUID();
  const proposalId = randomUUID();
  const settlements: Array<Parameters<TurnStore["settle"]>[0]> = [];
  let receipt: Receipt | undefined;
  let proposal: Proposal | undefined;
  const store: TurnStore = {
    async claim(request) {
      if (receipt) return { kind: "replay", receipt, proposal };
      if (!request.allowNew) return { kind: "missing" };
      return { kind: "accepted", turnId, lease, snapshot, profile: initialProfile, constraints };
    },
    async settle(s) {
      settlements.push(s);
      receipt = { turnId, status: s.status, ...(s.proposal ? { proposalId } : {}) };
      proposal = s.proposal;
      return receipt;
    },
    async decide() {
      throw new Error("Approval decisions use the real database tests");
    },
  };
  const runner = createTurnRunner({
    model,
    store,
    catalog: fixtureCatalog,
    authenticate: async () => ({ id: owner }),
    verifyTurnstile: async () => true,
    userPseudonym: () => "pseudonymous-fixture",
    origin,
    consentVersion: "eval-v1",
    globalLimit: 5,
    dailyTokenLimit: turnReservation * 2,
    rulesMode: "draft",
    ...overrides,
  });
  async function run(text = input.text, signal?: AbortSignal) {
    return collect(runner.runTurn(conversation, { ...input, text }, signal));
  }
  return { ...runner, run, conversation, input, settlements };
}

export async function collect(source: AsyncIterable<TurnEvent>) {
  const events: TurnEvent[] = [];
  for await (const event of source) events.push(event);
  return events;
}
