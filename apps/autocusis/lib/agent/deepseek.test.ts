import { createHmac } from "node:crypto";
import { afterEach, expect, test, vi } from "vitest";
import {
  deepSeekTransport,
  maxOutputTokens,
  maxRequestBytes,
  plannerDeepSeek,
  providerUserId,
} from "./deepseek.ts";
import { constraints, harness, owner } from "./test-fixtures.ts";

const key = "synthetic-pseudonym-secret-for-tests";

function eventStream(delta: object, finish = "stop") {
  const event = (value: object) => `data: ${JSON.stringify(value)}\n\n`;
  return new Response(
    event({ choices: [{ index: 0, delta }] }) +
      event({ choices: [{ index: 0, delta: {}, finish_reason: finish }] }) +
      event({
        choices: [],
        usage: { prompt_tokens: 100, completion_tokens: 20, total_tokens: 120 },
      }) +
      "data: [DONE]\n\n",
    { headers: { "content-type": "text/event-stream" } },
  );
}

type Schema = {
  type?: string;
  properties?: Record<string, Schema>;
  required?: string[];
  additionalProperties?: boolean;
  items?: Schema;
  anyOf?: Schema[];
  [key: string]: unknown;
};
function checkSchema(schema: Schema) {
  for (const unsupported of [
    "$schema",
    "minLength",
    "maxLength",
    "minItems",
    "maxItems",
    "oneOf",
    "allOf",
  ]) {
    expect(schema).not.toHaveProperty(unsupported);
  }
  if (schema.type === "object") {
    expect(schema.additionalProperties).toBe(false);
    expect([...(schema.required ?? [])].sort()).toEqual(
      Object.keys(schema.properties ?? {}).sort(),
    );
    for (const child of Object.values(schema.properties ?? {})) checkSchema(child);
  }
  if (schema.items) checkSchema(schema.items);
  for (const child of schema.anyOf ?? []) checkSchema(child);
}

afterEach(() => vi.unstubAllEnvs());

test("serializes strict beta functions and pseudonymous user_id through the pinned provider", async () => {
  vi.stubEnv("AUTOCUSIS_DEEPSEEK_API_KEY", "test-key");
  vi.stubEnv("AUTOCUSIS_DEEPSEEK_USER_SECRET", key);
  vi.stubEnv("AUTOCUSIS_DEEPSEEK_MODEL", "");
  const wire: string[] = [];
  const fetcher: typeof fetch = async (url, init) => {
    expect(url).toBe("https://api.deepseek.com/beta/chat/completions");
    expect(init?.signal).toBeInstanceOf(AbortSignal);
    wire.push(String(init?.body));
    if (wire.length === 1) {
      return eventStream(
        {
          tool_calls: [
            {
              index: 0,
              id: "call-1",
              type: "function",
              function: {
                name: "solve_term",
                arguments: JSON.stringify({
                  termCode: "2610",
                  courses: [{ code: "CSCI2100", classNumbers: [] }],
                  constraints,
                }),
              },
            },
          ],
        },
        "tool_calls",
      );
    }
    return eventStream({ content: "Check CSCI 2100 in the timetable." });
  };
  const { run, settlements } = harness(plannerDeepSeek(fetcher), { userPseudonym: providerUserId });
  const events = await run("Plan my timetable. Email fixture@example.test.");
  expect(events.at(-1)).toMatchObject({ type: "done", receipt: { status: "complete" } });
  expect(settlements[0].actualTokens).toBe(240);
  expect(wire).toHaveLength(2);
  const names = new Set<string>();
  for (const request of wire) {
    const body = JSON.parse(request);
    expect(body).toMatchObject({
      model: "deepseek-flash",
      max_tokens: maxOutputTokens,
      thinking: { type: "disabled" },
      user_id: createHmac("sha256", key)
        .update(JSON.stringify(["autocusis-deepseek", owner]))
        .digest("hex"),
    });
    expect(request).not.toContain(owner);
    expect(request).not.toContain("fixture@example.test");
    for (const entry of body.tools) {
      expect(entry).toMatchObject({ type: "function", function: { strict: true } });
      expect(entry.function.parameters.type).toBe("object");
      checkSchema(entry.function.parameters);
      names.add(entry.function.name);
    }
  }
  expect([...names].sort()).toEqual([
    "audit_progress",
    "explain_requirement",
    "get_course",
    "plan_degree",
    "save_plan",
    "search_courses",
    "set_constraints",
    "solve_term",
    "update_profile",
  ]);
});

test("retries two HTTP 429s on the same request then accepts a successful response", async () => {
  const fetcher = vi
    .fn<typeof fetch>()
    .mockResolvedValueOnce(new Response("busy", { status: 429 }))
    .mockResolvedValueOnce(new Response("busy", { status: 429 }))
    .mockResolvedValueOnce(new Response("ok"));
  const response = await deepSeekTransport(fetcher, () => 0)("https://api.deepseek.com/beta", {
    body: "{}",
  });
  expect(await response.text()).toBe("ok");
  expect(fetcher).toHaveBeenCalledTimes(3);
});

test("returns busy on exhaustion and releases unused generation tokens", async () => {
  vi.stubEnv("AUTOCUSIS_DEEPSEEK_API_KEY", "test-key");
  const fetcher = vi.fn<typeof fetch>().mockImplementation(
    async () =>
      new Response('{"error":{"message":"busy","type":"rate_limit"}}', {
        status: 429,
        headers: { "content-type": "application/json" },
      }),
  );
  const { run, settlements } = harness(plannerDeepSeek(fetcher));
  expect((await run()).at(-1)).toMatchObject({ type: "done", receipt: { status: "busy" } });
  expect(fetcher).toHaveBeenCalledTimes(3);
  expect(settlements[0]).toMatchObject({ actualTokens: 0 });
});

test("aborts a retry wait and rejects oversized prompts before fetch", async () => {
  const controller = new AbortController();
  const fetcher = vi.fn<typeof fetch>().mockImplementation(async () => {
    controller.abort();
    return new Response("busy", { status: 429 });
  });
  const transport = deepSeekTransport(fetcher);
  await expect(
    transport("https://api.deepseek.com/beta", { body: "x".repeat(maxRequestBytes + 1) }),
  ).rejects.toThrow("exceeds");
  expect(fetcher).not.toHaveBeenCalled();
  await expect(
    transport("https://api.deepseek.com/beta", { body: "{}", signal: controller.signal }),
  ).rejects.toMatchObject({ name: "AbortError" });
  expect(fetcher).toHaveBeenCalledTimes(1);
});
