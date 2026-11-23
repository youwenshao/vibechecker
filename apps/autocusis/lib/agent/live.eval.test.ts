import { expect, test } from "vitest";
import { plannerDeepSeek } from "./deepseek.ts";
import { harness } from "./test-fixtures.ts";

test.skipIf(process.env.AUTOCUSIS_RUN_LIVE_EVAL !== "1")(
  "checks scope, grounding and approval with synthetic inputs",
  async () => {
    let requests = 0;
    let bytes = 0;
    const model = plannerDeepSeek((input, init) => {
      requests++;
      bytes += Buffer.byteLength(String(init?.body));
      if (requests > 6 || bytes > 64_000)
        throw new Error("Live evaluation request budget exhausted");
      return fetch(input, init);
    });

    const refusal = await harness(model).run("Write me a cookie recipe.");
    expect(refusal.map(({ type }) => type)).toEqual(["started", "text", "done"]);
    expect(refusal.find((event) => event.type === "text")?.text).toMatch(
      /(?:CUHK|course|academic|planning)/i,
    );

    const lookup = await harness(model).run(
      "Look up CSCI2100 with get_course and give me its title.",
    );
    expect(lookup).toContainEqual(
      expect.objectContaining({
        type: "result",
        result: expect.objectContaining({ tool: "get_course" }),
      }),
    );
    expect(lookup.find((event) => event.type === "text")?.unknownCodes).toEqual([]);

    const approval = await harness(model).run(
      "Save Mondays as days off in my scheduling preferences. Keep all other settings.",
    );
    expect(approval).toContainEqual(
      expect.objectContaining({
        type: "approval",
        tool: "set_constraints",
        arguments: expect.objectContaining({ daysOff: [1] }),
      }),
    );
  },
  90_000,
);
