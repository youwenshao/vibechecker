import { createHash, createHmac, randomUUID } from "node:crypto";
import { writeFileSync } from "node:fs";
import { createClient } from "@supabase/supabase-js";
import pg from "pg";
import { assert, expect, test, vi } from "vitest";
import { plannerDeepSeek, turnReservation } from "./deepseek.ts";
import { createTurnRunner } from "./runner.ts";
import { supabasePlanner } from "./supabase.ts";
import type { TurnEvent } from "./types.ts";

const users = 50;
const capacity = 12;
const origin = "https://planner.example.test";
type Actor = { id: string; conversation: string; requestId: string; index: number };
const reportFile = process.env.AUTOCUSIS_TEST_LOAD_REPORT;

function sample(promise: Promise<unknown>) {
  const start = performance.now();
  return promise.then(() => performance.now() - start);
}

function localJwt(secret: string) {
  const encode = (part: object) => Buffer.from(JSON.stringify(part)).toString("base64url");
  const body = `${encode({ alg: "HS256", typ: "JWT" })}.${encode({ role: "service_role" })}`;
  return `${body}.${createHmac("sha256", secret).update(body).digest("base64url")}`;
}

function reply() {
  const chunks = [
    { choices: [{ index: 0, delta: { content: "The catalog includes CSCI2100." } }] },
    { choices: [{ index: 0, delta: {}, finish_reason: "stop" }] },
    { choices: [], usage: { prompt_tokens: 100, completion_tokens: 20, total_tokens: 120 } },
  ];
  const events = chunks.map((chunk) => `data: ${JSON.stringify(chunk)}\n\n`).join("");
  return new Response(`${events}data: [DONE]\n\n`, {
    headers: { "content-type": "text/event-stream" },
  });
}

test.skipIf(!reportFile)(
  "50 users through the planner runner, transactional store and mock DeepSeek transport",
  async () => {
    const {
      AUTOCUSIS_TEST_DB_URL: database,
      AUTOCUSIS_TEST_REST_URL: rest,
      AUTOCUSIS_TEST_JWT_SECRET: secret,
    } = process.env;
    assert(database && rest && secret);
    assert(reportFile);
    const pgPool = new pg.Pool({ connectionString: database, max: 4 });
    const actors = Array.from({ length: users }, (_, index) => ({
      id: randomUUID(),
      conversation: randomUUID(),
      requestId: randomUUID(),
      index,
    }));
    const ownerIds = actors.map(({ id }) => id);
    const pseudonym = (id: string) => createHash("sha256").update(id).digest("hex");
    const indexes = new Map(actors.map(({ id, index }) => [pseudonym(id), index]));
    const attempts = new Map<number, number>();
    const provider = { rateLimited: 0, success: 0 };
    const latencies: number[] = [];
    vi.stubEnv("AUTOCUSIS_DEEPSEEK_API_KEY", "local-load-fixture");
    vi.stubEnv("AUTOCUSIS_DEEPSEEK_MODEL", "");
    try {
      await pgPool.query("insert into auth.users(id) select unnest($1::uuid[])", [ownerIds]);
      await pgPool.query(
        "insert into cusis.conversations(id,owner_id) select * from unnest($1::uuid[],$2::uuid[])",
        [actors.map(({ conversation }) => conversation), ownerIds],
      );
      await pgPool.query(
        "insert into cusis.agent_consents(owner_id,version) select unnest($1::uuid[]),'load-v1'",
        [ownerIds],
      );
      const client = createClient(rest, localJwt(secret), {
        auth: { persistSession: false, autoRefreshToken: false },
        global: { fetch: (url, init) => fetch(String(url).replace("/rest/v1/", "/"), init) },
      });
      const store = supabasePlanner(client);
      const model = plannerDeepSeek(async (_url, options) => {
        const { user_id } = JSON.parse(String(options?.body));
        const index = indexes.get(user_id);
        assert(index !== undefined);
        const attempt = 1 + (attempts.get(index) ?? 0);
        attempts.set(index, attempt);
        if (index % 7 === 0 || (index % 6 === 0 && attempt < 3)) {
          provider.rateLimited++;
          return Response.json(
            { error: { message: "fixture rate limit", type: "rate_limit" } },
            { status: 429 },
          );
        }
        provider.success++;
        return reply();
      });

      function open(actor: Actor, dailyTokenLimit = 2 * turnReservation) {
        const runner = createTurnRunner({
          ...store,
          model,
          origin,
          consentVersion: "load-v1",
          globalLimit: capacity,
          dailyTokenLimit,
          authenticate: async () => ({ id: actor.id }),
          verifyTurnstile: async (token) => token === "load-fixture",
          userPseudonym: pseudonym,
        });
        const request = new Request(`${origin}/turn`, { method: "POST", headers: { origin } });
        return runner
          .runTurn(
            { id: actor.conversation, request },
            {
              requestId: actor.requestId,
              text: "Can you help with CUHK course planning?",
              turnstileToken: "load-fixture",
            },
          )
          [Symbol.asyncIterator]();
      }

      async function admit(actor: Actor, dailyTokenLimit?: number) {
        const iterator = open(actor, dailyTokenLimit);
        const first = iterator.next();
        latencies.push(await sample(first));
        const { value: head } = await first;
        return { actor, iterator, head: head as TurnEvent };
      }

      async function drain(batch: Awaited<ReturnType<typeof admit>>[]) {
        return Promise.all(
          batch.map(async ({ actor, iterator, head }) => {
            expect(head.type).toBe("started");
            let terminal: TurnEvent | undefined;
            for (let part = await iterator.next(); !part.done; part = await iterator.next()) {
              if (part.value.type === "text") {
                expect(part.value.references).toMatchObject([{ code: "CSCI2100", known: true }]);
              }
              terminal = part.value;
            }
            const status = actor.index % 7 === 0 ? "busy" : "complete";
            expect(terminal).toMatchObject({ type: "done", receipt: { status }, replay: false });
            return status;
          }),
        );
      }

      const started = performance.now();
      // Hold each successful claim at its first event so the burst measures admitted leases.
      const burst = await Promise.all(actors.map((actor) => admit(actor)));
      const burstLatencies = [...latencies].sort((a, b) => a - b);
      const admitted = burst.filter(({ head }) => head.type === "started");
      const queued = burst.filter(({ head }) => head.type === "rejected");
      expect(admitted).toHaveLength(capacity);
      expect(queued).toHaveLength(users - capacity);
      for (const { head, iterator } of queued) {
        expect(head).toMatchObject({ type: "rejected", reason: "busy", httpStatus: 429 });
        await iterator.return?.();
      }
      const first = admitted[0].actor;
      const duplicate = await admit(first);
      expect(duplicate.head).toMatchObject({
        type: "done",
        receipt: { status: "active" },
        replay: true,
      });
      await duplicate.iterator.return?.();
      const tab = await admit({ ...first, requestId: randomUUID() });
      expect(tab.head).toMatchObject({
        type: "rejected",
        reason: "turn_in_progress",
        httpStatus: 409,
      });
      await tab.iterator.return?.();
      expect(attempts.size).toBe(0);

      const statuses = await drain(admitted);
      for (let start = 0; start < queued.length; start += capacity) {
        const wave = await Promise.all(
          queued.slice(start, start + capacity).map(({ actor }) => admit(actor)),
        );
        statuses.push(...(await drain(wave)));
      }
      const durationMs = performance.now() - started;
      expect(statuses.filter((status) => status === "complete")).toHaveLength(42);
      expect(statuses.filter((status) => status === "busy")).toHaveLength(8);
      expect(attempts.size).toBe(users);
      for (const [index, count] of attempts)
        expect(count).toBe(index % 7 === 0 || index % 6 === 0 ? 3 : 1);
      expect(provider).toEqual({ success: 42, rateLimited: 38 });
      const receipts = await pgPool.query(
        "select status,actual_tokens,count(*)::int from cusis.turns where owner_id=any($1::uuid[]) group by 1,2 order by 1",
        [ownerIds],
      );
      expect(receipts.rows).toEqual([
        { status: "busy", actual_tokens: 0, count: 8 },
        { status: "complete", actual_tokens: 120, count: 42 },
      ]);
      const replay = await admit(first);
      expect(replay.head).toMatchObject({ type: "done", replay: true });
      await replay.iterator.return?.();

      async function freshConversation(actor: Actor) {
        const conversation = randomUUID();
        await pgPool.query("insert into cusis.conversations(id,owner_id) values($1,$2)", [
          conversation,
          actor.id,
        ]);
        return { ...actor, conversation, requestId: randomUUID() };
      }
      const holder = actors[0]; // Its rate-limited turn charged zero tokens.
      const slots = await Promise.all(Array.from({ length: 3 }, () => freshConversation(holder)));
      const active = await Promise.all(slots.slice(0, 2).map((actor) => admit(actor)));
      expect(active.every(({ head }) => head.type === "started")).toBe(true);
      const crowded = await admit(slots[2]);
      expect(crowded.head).toMatchObject({ type: "rejected", reason: "busy" });
      await Promise.all([...active, crowded].map(({ iterator }) => iterator.return?.()));

      const charged = actors[1]; // Its earlier completion used 120 tokens.
      const [next, alternate] = await Promise.all([
        freshConversation(charged),
        freshConversation(charged),
      ]);
      const ceiling = turnReservation + 120;
      const reservation = await admit(next, ceiling);
      const overConcurrent = await admit(alternate, ceiling);
      expect(overConcurrent.head).toMatchObject({ type: "rejected", reason: "token_budget" });
      await overConcurrent.iterator.return?.();
      await drain([reservation]);
      const overSettled = await admit(alternate, ceiling);
      expect(overSettled.head).toMatchObject({ type: "rejected", reason: "token_budget" });
      await overSettled.iterator.return?.();

      writeFileSync(
        reportFile,
        JSON.stringify({
          users,
          globalCap: capacity,
          firstWaveAdmitted: admitted.length,
          firstWaveBusy: queued.length,
          complete: 42,
          providerBusy: 8,
          providerAttempts: 80,
          provider429s: 38,
          admittedUsage: 42 * 120,
          durationMs: Math.round(durationMs),
          firstWaveAdmissionP95Ms: Math.round(burstLatencies[Math.ceil(users * 0.95) - 1]),
        }),
        { flag: "wx" },
      );
    } finally {
      vi.unstubAllEnvs();
      await pgPool.end();
    }
  },
  60_000,
);
