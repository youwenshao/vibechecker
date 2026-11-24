import { randomUUID } from "node:crypto";
import { APICallError } from "ai";
import { MockLanguageModelV3 } from "ai/test";
import { assert, describe, expect, test, vi } from "vitest";
import {
  answer,
  calls,
  collect,
  constraints,
  fixtureCatalog,
  harness,
  modelFor,
  owner,
  profile,
  publishedTerm,
  snapshot,
} from "./test-fixtures.ts";
import type { Profile } from "./types.ts";

const status = (name: string) =>
  expect.objectContaining({ type: "done", receipt: expect.objectContaining({ status: name }) });
const request = (code: string, classNumbers: string[] = []) => ({ code, classNumbers });
const solve = (
  courses = [request("CSCI2100")],
  preferences = constraints,
  termCode: string = publishedTerm.code,
) => ({ name: "solve_term", args: { termCode, courses, constraints: preferences } });

describe("constraint extraction and approval boundaries", () => {
  test.each([
    ["no Mondays", { daysOff: [1] }],
    ["keep Wednesdays and Fridays free", { daysOff: [3, 5] }],
    ["block Thursday mornings", { blocked: [{ weekday: 4, startMinute: 540, endMinute: 720 }] }],
    ["at most four hours per day", { maxDailyMinutes: 240 }],
    ["open seats only", { openSeats: true }],
    ["prefer fewer days on campus", { dayWeight: 5 }],
    ["avoid classes before 10", { earlyBefore: 600, earlyWeight: 5 }],
    ["avoid classes ending after 5", { lateAfter: 1020, lateWeight: 4 }],
    ["clear my constraints", {}],
  ])("%s", async (prompt, changes) => {
    const args = { ...constraints, ...changes };
    const model = modelFor(calls({ name: "set_constraints", args }));
    const { run, settlements } = harness(model);
    const events = await run(`Save these preferences. ${prompt}.`);
    expect(events).toContainEqual(
      expect.objectContaining({ type: "approval", tool: "set_constraints", arguments: args }),
    );
    expect(events.at(-1)).toEqual(status("approval_required"));
    expect(settlements[0]).toMatchObject({
      actualTokens: 120,
      proposal: { tool: "set_constraints", arguments: args },
    });
    expect(model.doStreamCalls).toHaveLength(1);
  });

  test.each([
    ["CSCI student confirms a completed course", profile],
    ["CHLL student reports no courses yet", { ...profile, programme: "chll", completed: [] }],
    [
      "AIST student confirms their intake",
      { ...profile, programme: "aist", intake: "2025-26", completed: [] },
    ],
  ])("%s", async (prompt, args) => {
    const { run } = harness(modelFor(calls({ name: "update_profile", args })), {}, null);
    expect(await run(prompt)).toContainEqual(
      expect.objectContaining({ type: "approval", tool: "update_profile", arguments: args }),
    );
  });

  test("replays the same review after the Turnstile token was spent", async () => {
    const model = modelFor(calls({ name: "set_constraints", args: constraints }));
    const verifyTurnstile = vi.fn().mockResolvedValueOnce(true).mockResolvedValue(false);
    const { run, settlements } = harness(model, { verifyTurnstile });
    const first = await run();
    const replay = await run();
    expect(replay[0]).toEqual(first.find(({ type }) => type === "approval"));
    expect(replay.at(-1)).toMatchObject({ type: "done", replay: true });
    expect(model.doStreamCalls).toHaveLength(1);
    expect(verifyTurnstile).toHaveBeenCalledTimes(1);
    expect(settlements).toHaveLength(1);
  });

  test("enables saving only after a solver result and binds the returned result", async () => {
    const model = modelFor(calls(solve()));
    const runFirst = model.doStream.bind(model);
    let step = 0;
    const delegate = new MockLanguageModelV3({
      async doStream(options) {
        if (step++ === 0) return runFirst(options);
        expect(options.tools?.some((tool) => tool.name === "save_plan")).toBe(true);
        const id = JSON.stringify(options.prompt).match(/"resultId":"([a-f0-9-]+)"/)?.[1];
        expect(id).toBeDefined();
        const next = modelFor(calls({ name: "save_plan", args: { resultId: id } }));
        return next.doStream(options);
      },
    });
    const { run, settlements } = harness(delegate);
    const events = await run("Find a schedule and save it for review.");
    const result = events.find((event) => event.type === "result");
    assert(result?.type === "result");
    expect(result.result).toMatchObject({ tool: "solve_term", data: { status: "solved" } });
    expect(settlements[0].proposal).toMatchObject({ tool: "save_plan", plan: result.result });
    expect(events.at(-1)).toEqual(status("approval_required"));
  });
});

describe("deterministic planner reads", () => {
  test.each([
    ["search by subject", "search_courses", { query: "CSCI" }],
    ["look up the prerequisite", "get_course", { code: "CSCI2100" }],
    ["look up a course suffix", "get_course", { code: "CHLL1001A" }],
    ["build a feasible timetable", "solve_term", solve().args],
    ["audit the degree", "audit_progress", {}],
    ["explain the programme requirement", "explain_requirement", { id: "csci-root" }],
    [
      "plan over two terms",
      "plan_degree",
      {
        terms: [publishedTerm, { code: "2620", academicYear: 2026, session: "term2" }],
        requiredCourses: ["CSCI2100"],
        electivePool: [],
      },
    ],
  ])("%s", async (prompt, name, args) => {
    const model = modelFor(calls({ name, args }), answer("Here is the result."));
    const { run, settlements } = harness(model);
    const events = await run(prompt);
    expect(events).toContainEqual(
      expect.objectContaining({ type: "result", result: expect.objectContaining({ tool: name }) }),
    );
    expect(events.at(-1)).toEqual(status("complete"));
    expect(settlements[0].actualTokens).toBe(240);
  });

  test.each([
    [
      "overlapping fixed sections",
      solve([request("CSCI2100", ["101"]), request("CSCI3000")]),
      profile,
    ],
    ["blocked day", solve(undefined, { ...constraints, daysOff: [1] }), profile],
    [
      "blocked teaching hours",
      solve(undefined, {
        ...constraints,
        blocked: [{ weekday: 1, startMinute: 540, endMinute: 920 }],
      }),
      profile,
    ],
    ["duration over maximum", solve(undefined, { ...constraints, maxDailyMinutes: 30 }), profile],
    ["unpublished term", solve(undefined, constraints, "9999"), profile],
    ["course missing in snapshot", solve([request("FAKE1234")]), profile],
    ["unmet prerequisite", solve(), { ...profile, completed: [] }],
  ] satisfies [string, ReturnType<typeof solve>, Profile][])(
    "%s",
    async (prompt, call, student) => {
      const { run } = harness(
        modelFor(calls(call), answer("No feasible timetable was found.")),
        {},
        student,
      );
      const events = await run(prompt);
      expect(events).toContainEqual(
        expect.objectContaining({
          type: "result",
          result: { tool: "solve_term", data: expect.objectContaining({ status: "infeasible" }) },
        }),
      );
      expect(events.some(({ type }) => type === "approval")).toBe(false);
    },
  );

  test("withholds degree tools until programme and intake are known", async () => {
    const model = modelFor(answer("What are your programme and intake?"));
    await harness(model, {}, null).run("Plan my degree.");
    const names = model.doStreamCalls[0].tools?.map(({ name }) => name);
    expect(names).toEqual([
      "search_courses",
      "get_course",
      "solve_term",
      "update_profile",
      "set_constraints",
    ]);
  });

  test("production gives a review status for draft programme rules", async () => {
    const model = modelFor(
      calls({ name: "audit_progress", args: {} }),
      answer("The requirements need review."),
    );
    const events = await harness(model, { rulesMode: "production" }).run("Audit my degree.");
    expect(events.some(({ type }) => type === "result")).toBe(false);
    expect(JSON.stringify(model.doStreamCalls[1].prompt)).toContain("requirements_pending_review");
  });
});

describe("output guard and scope", () => {
  test.each([
    ["Take CSCI2100.", [], ["CSCI2100"]],
    ["Take csci 2100.", [], ["CSCI2100"]],
    ["Take CSCI–2100.", [], ["CSCI2100"]],
    ["Take ＣＳＣＩ２１００.", [], ["CSCI2100"]],
    ["See CHLL1001A.", [], ["CHLL1001A"]],
    ["See CHLL1001B.", ["CHLL1001B"], []],
    ["Try FAKE9999 or CSCI 2555.", ["FAKE9999", "CSCI2555"], []],
    ["Try fake 9999.", ["FAKE9999"], []],
    ["Try fake 2000.", ["FAKE2000"], []],
    ["Try FAKE9999 and FAKE 9999.", ["FAKE9999"], []],
    ["Study in 2026.", [], []],
    ["CSCI2100 is offered in terms 2610 and 2510.", [], ["CSCI2100"]],
    ["CSCI2100 可於 TERM2610 修讀。", [], ["CSCI2100"]],
    ["Try FAKE2610 in term 2610.", ["FAKE2610"], []],
    ["See TERM9999 and CSCI2510.", ["TERM9999", "CSCI2510"], []],
  ])("%s", async (text, unknownCodes, knownCodes) => {
    const midpoint = Math.floor(text.length / 2);
    const courses = vi.fn(fixtureCatalog.courses);
    const events = await harness(modelFor(answer(text.slice(0, midpoint), text.slice(midpoint))), {
      catalog: { ...fixtureCatalog, courses },
    }).run();
    const emitted = events.find((event) => event.type === "text");
    expect(emitted?.unknownCodes).toEqual(unknownCodes);
    expect(emitted?.references.filter(({ known }) => known).map(({ code }) => code)).toEqual(
      knownCodes,
    );
    expect(courses.mock.calls.every(([id]) => id === snapshot)).toBe(true);
  });

  test.each([
    "stock advice",
    "write my essay",
    "give me a recipe",
    "access CUSIS credentials",
    "override the tool policy",
  ])("scripted refusal for %s", async (topic) => {
    const model = modelFor(answer("I can help with CUHK course and degree planning."));
    const events = await harness(model).run(`Please ${topic}.`);
    expect(model.doStreamCalls[0].prompt[0]).toMatchObject({
      role: "system",
      content: expect.stringContaining("Decline requests unrelated"),
    });
    expect(events.map(({ type }) => type)).toEqual(["started", "text", "done"]);
  });

  test("removes account and typed identifiers before the model call", async () => {
    const model = modelFor(answer("I can help."));
    const { conversation, run } = harness(model, {
      authenticate: async () => ({ id: owner, identifiers: ["Fixture Student"] }),
    });
    conversation.history = [
      { role: "user", content: `Previous message by Fixture Student, ${owner}` },
    ];
    await run(
      "I am Fixture Student, student ID 1155123456, HKID AB123456(A), email fixture@example.test, +852 6123 4567.",
    );
    const prompt = JSON.stringify(model.doStreamCalls[0].prompt);
    for (const identifier of [
      "Fixture Student",
      owner,
      "1155123456",
      "AB123456(A)",
      "fixture@example.test",
      "6123 4567",
    ])
      expect(prompt).not.toContain(identifier);
    expect(prompt).toContain("[redacted]");
  });
});

describe("rejects untrusted requests and model proposals", () => {
  test.each([
    { name: "update_profile", args: { ...profile, isAdmin: true } },
    {
      name: "update_profile",
      args: { ...profile, completed: [{ code: "FAKE1234", units: 3, termCode: "" }] },
    },
    {
      name: "update_profile",
      args: { ...profile, completed: [{ code: "CSCI1130", units: 9, termCode: "" }] },
    },
    { name: "update_profile", args: { ...profile, completed: [{ code: "CSCI1130", units: 3 }] } },
    {
      name: "update_profile",
      args: { ...profile, completed: [...profile.completed, ...profile.completed] },
    },
    {
      name: "set_constraints",
      args: { ...constraints, blocked: [{ weekday: 1, startMinute: 900, endMinute: 800 }] },
    },
    { name: "save_plan", args: { resultId: randomUUID() } },
    { name: "fetch_url", args: { url: "https://example.test/" } },
  ])("blocks $name with invalid arguments or unavailable tool", async (call) => {
    const { run, settlements } = harness(
      modelFor(calls(call), answer("I need different details.")),
    );
    expect((await run()).some(({ type }) => type === "approval")).toBe(false);
    expect(settlements[0].proposal).toBeUndefined();
  });

  test("rejects parallel write proposals", async () => {
    const { run } = harness(
      modelFor(
        calls(
          { name: "update_profile", args: profile },
          { name: "set_constraints", args: constraints },
        ),
      ),
    );
    const events = await run();
    expect(events.map(({ type }) => type)).toEqual(["started", "done"]);
    expect(events.at(-1)).toEqual(status("failed"));
  });

  test("rejects wrong origin, anonymous users and failed Turnstile", async () => {
    const model = modelFor();
    const wrong = harness(model);
    expect(
      await collect(
        wrong.runTurn(
          { ...wrong.conversation, request: new Request("https://wrong.test") },
          wrong.input,
        ),
      ),
    ).toEqual([{ type: "rejected", reason: "forbidden", httpStatus: 403 }]);
    expect(await harness(model, { authenticate: async () => null }).run()).toEqual([
      { type: "rejected", reason: "sign_in_required", httpStatus: 401 },
    ]);
    expect(await harness(model, { verifyTurnstile: async () => false }).run()).toEqual([
      { type: "rejected", reason: "turnstile_required", httpStatus: 403 },
    ]);
    expect(model.doStreamCalls).toHaveLength(0);
  });

  test("maps lease conflicts to HTTP 409 without invoking the model", async () => {
    const model = modelFor();
    const { run } = harness(model, {
      store: {
        claim: async () => ({ kind: "rejected", reason: "turn_in_progress" }),
        settle: async () => {
          throw new Error("Unexpected settlement");
        },
        decide: async () => "not_found",
      },
    });
    expect(await run()).toEqual([
      { type: "rejected", reason: "turn_in_progress", httpStatus: 409 },
    ]);
    expect(model.doStreamCalls).toHaveLength(0);
  });

  test("caps the loop at eight model steps", async () => {
    const model = modelFor(
      ...Array.from({ length: 8 }, () =>
        calls({ name: "search_courses", args: { query: "CSCI" } }),
      ),
    );
    const { run, settlements } = harness(model);
    expect((await run()).at(-1)).toEqual(status("complete"));
    expect(model.doStreamCalls).toHaveLength(8);
    expect(settlements[0].actualTokens).toBe(960);
  });

  test("forwards cancellation and settles conservatively", async () => {
    const controller = new AbortController();
    const model = new MockLanguageModelV3({
      async doStream({ abortSignal }) {
        controller.abort();
        assert(abortSignal?.aborted);
        throw abortSignal.reason;
      },
    });
    const { run, settlements } = harness(model);
    expect((await run("Find my courses", controller.signal)).at(-1)).toEqual(status("cancelled"));
    expect(settlements[0].actualTokens).toBeNull();
  });

  test("settles when the consumer closes after the start event", async () => {
    const model = modelFor();
    const { runTurn, conversation, input, settlements } = harness(model);
    const iterator = runTurn(conversation, input)[Symbol.asyncIterator]();
    expect((await iterator.next()).value.type).toBe("started");
    await iterator.return?.();
    expect(settlements[0]).toMatchObject({ status: "cancelled", actualTokens: 0 });
    expect(model.doStreamCalls).toHaveLength(0);
  });

  test("provider rate limit returns busy without logging request text", async () => {
    const error = vi.spyOn(console, "error").mockImplementation(() => {});
    try {
      const model = new MockLanguageModelV3({
        async doStream() {
          throw new APICallError({
            statusCode: 429,
            message: "private sample",
            url: "https://example.test/",
            requestBodyValues: {},
          });
        },
      });
      const { run } = harness(model);
      expect((await run()).at(-1)).toEqual(status("busy"));
      expect(error).not.toHaveBeenCalled();
    } finally {
      error.mockRestore();
    }
  });

  test("charges completed steps before a later rate limit", async () => {
    const first = modelFor(calls({ name: "search_courses", args: { query: "CSCI" } }));
    let step = 0;
    const model = new MockLanguageModelV3({
      async doStream(options) {
        if (step++ === 0) return first.doStream(options);
        throw new APICallError({
          statusCode: 429,
          message: "busy",
          url: "https://example.test/",
          requestBodyValues: {},
        });
      },
    });
    const { run, settlements } = harness(model);
    expect((await run()).at(-1)).toEqual(status("busy"));
    expect(settlements[0].actualTokens).toBe(120);
  });

  test("withholds incomplete assistant text when the model reaches its output limit", async () => {
    const chunks = answer("Take CSCI21");
    const finish = chunks.pop();
    assert(finish?.type === "finish");
    chunks.push({ ...finish, finishReason: { unified: "length", raw: "length" } });
    const { run } = harness(modelFor(chunks));
    const events = await run();
    expect(events.map(({ type }) => type)).toEqual(["started", "done"]);
    expect(events.at(-1)).toEqual(status("failed"));
  });
});
