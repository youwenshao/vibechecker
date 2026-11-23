import { randomUUID } from "node:crypto";
import pg from "pg";
import { afterAll, assert, beforeAll, describe, expect, test } from "vitest";
import { constraints, profile } from "./test-fixtures.ts";
import type { ApprovalStatus, Claim, ClaimInput, Proposal, Receipt, Settlement } from "./types.ts";

const url = process.env.CUSIS_TEST_DATABASE_URL;
const version = "test-consent-v1";
const actors = [
  ...Array.from({ length: 12 }, () => ({
    id: randomUUID(),
    conversations: [randomUUID(), randomUUID(), randomUUID()],
  })),
  ...Array.from({ length: 50 }, () => ({ id: randomUUID(), conversations: [randomUUID()] })),
];
const actorIds = actors.map(({ id }) => id);
let pool: pg.Pool;
let snapshot: string;
let seeded = false;
const pClaim = "select cusis.claim_turn($1,$2,$3,$4,$5,$6,$7,$8,$9) as result";
type Accepted = Extract<Claim, { kind: "accepted" }>;

async function asRole<T>(
  role: "service_role" | "authenticated" | "anon",
  sql: string,
  args: unknown[] = [],
) {
  const conn = await pool.connect();
  try {
    await conn.query("begin");
    await conn.query(`set local role ${role}`);
    const result = await conn.query(sql, args);
    await conn.query("commit");
    return result.rows[0]?.result as T;
  } catch (error) {
    await conn.query("rollback");
    throw error;
  } finally {
    conn.release();
  }
}
function claimArgs(actor: (typeof actors)[number], options: Partial<ClaimInput> = {}) {
  const request = {
    owner: actor.id,
    conversationId: actor.conversations[0],
    requestId: randomUUID(),
    consentVersion: version,
    leaseSeconds: 30,
    globalLimit: 20,
    reserve: 100,
    dailyLimit: 1000,
    allowNew: true,
    ...options,
  };
  return [
    request.owner,
    request.conversationId,
    request.requestId,
    request.consentVersion,
    request.leaseSeconds,
    request.globalLimit,
    request.reserve,
    request.dailyLimit,
    request.allowNew,
  ];
}
const claim = (actor: (typeof actors)[number], options?: Partial<ClaimInput>) =>
  asRole<Claim>("service_role", pClaim, claimArgs(actor, options));

function accepted(result: Claim): Accepted {
  if (result.kind !== "accepted") throw new Error(`Unexpected claim: ${JSON.stringify(result)}`);
  return result;
}
function proposalId(receipt: Receipt) {
  assert(receipt.proposalId);
  return receipt.proposalId;
}
const settle = (
  turn: Accepted,
  status: Settlement = "complete",
  tokens: number | null = 20,
  proposal?: Proposal,
) =>
  asRole<Receipt>("service_role", "select cusis.consume_tokens($1,$2,$3,$4,$5) as result", [
    turn.turnId,
    turn.lease,
    status,
    tokens,
    proposal ?? null,
  ]);
const decide = (
  actor: (typeof actors)[number],
  proposal: string,
  approved = true,
  conversation = actor.conversations[0],
) =>
  asRole<ApprovalStatus>("service_role", "select cusis.decide_proposal($1,$2,$3,$4,$5) as result", [
    actor.id,
    conversation,
    proposal,
    version,
    approved,
  ]);
const consent = (owner: string, enabled: boolean, label = version) =>
  asRole<boolean>("service_role", "select cusis.set_agent_consent($1,$2,$3) as result", [
    owner,
    label,
    enabled,
  ]);

describe.skipIf(!url)("local Supabase Postgres agent transactions", () => {
  beforeAll(async () => {
    pool = new pg.Pool({ connectionString: url, max: 20 });
    snapshot = (await pool.query("select snapshot_id from cusis.current_snapshot")).rows[0]
      ?.snapshot_id;
    if (!snapshot)
      throw new Error("Run the catalog integration test first to stage a test snapshot");
    await pool.query("insert into auth.users(id) select unnest($1::uuid[])", [actorIds]);
    seeded = true;
    const conversations = actors.flatMap(({ id, conversations }) =>
      conversations.map((conversation) => [conversation, id]),
    );
    await pool.query(
      "insert into cusis.conversations(id,owner_id) select * from unnest($1::uuid[], $2::uuid[])",
      [conversations.map(([id]) => id), conversations.map(([, owner]) => owner)],
    );
    await pool.query(
      "insert into cusis.agent_consents(owner_id,version) select unnest($1::uuid[]),$2",
      [actorIds, version],
    );
  });

  afterAll(async () => {
    if (!pool) return;
    try {
      if (seeded) await pool.query("delete from auth.users where id = any($1::uuid[])", [actorIds]);
    } finally {
      await pool.end();
    }
  });

  test("service-only RPCs reject client roles, wrong owners and wrong consent", async () => {
    const [owner, stranger] = actors;
    for (const role of ["anon", "authenticated"] as const) {
      await expect(asRole(role, pClaim, claimArgs(owner))).rejects.toMatchObject({ code: "42501" });
      await expect(asRole(role, "select * from cusis.planner_state")).rejects.toMatchObject({
        code: "42501",
      });
      await expect(asRole(role, "select * from cusis.write_proposals")).rejects.toMatchObject({
        code: "42501",
      });
      await expect(
        asRole(role, "select cusis.decide_proposal($1,$2,$3,$4,true)", [
          owner.id,
          owner.conversations[0],
          randomUUID(),
          version,
        ]),
      ).rejects.toMatchObject({ code: "42501" });
    }
    expect(await claim(stranger, { conversationId: owner.conversations[0] })).toEqual({
      kind: "rejected",
      reason: "forbidden",
    });
    expect(await claim(owner, { consentVersion: "different" })).toEqual({
      kind: "rejected",
      reason: "consent_required",
    });
    expect(await claim(owner, { allowNew: false })).toEqual({ kind: "missing" });
  });

  test("serializes duplicate client requests and a second tab, then releases the turn", async () => {
    const actor = actors[0];
    const requestId = randomUUID();
    const results = await Promise.all(Array.from({ length: 6 }, () => claim(actor, { requestId })));
    const turns = results.filter((result) => result.kind === "accepted");
    expect(turns).toHaveLength(1);
    const [turn] = turns;
    expect(turn.snapshot).toBe(snapshot);
    expect(results.filter((result) => result.kind === "replay")).toEqual(
      Array(5).fill({ kind: "replay", receipt: { turnId: turn.turnId, status: "active" } }),
    );
    expect(await claim(actor)).toEqual({ kind: "rejected", reason: "turn_in_progress" });
    await expect(settle({ ...turn, lease: randomUUID() })).rejects.toMatchObject({ code: "P0001" });
    expect(await settle(turn)).toEqual({ turnId: turn.turnId, status: "complete" });
    expect(await settle(turn, "cancelled", 5)).toEqual({ turnId: turn.turnId, status: "complete" });
    expect(await claim(actor, { requestId, allowNew: false })).toEqual({
      kind: "replay",
      receipt: { turnId: turn.turnId, status: "complete" },
    });
    const next = accepted(await claim(actor));
    await settle(next);
  });

  test("admits at most two simultaneous turns across one user's conversations", async () => {
    const actor = actors[1];
    const results = await Promise.all(
      actor.conversations.map((conversationId) => claim(actor, { conversationId })),
    );
    const turns = results.filter((result) => result.kind === "accepted");
    expect(turns).toHaveLength(2);
    expect(results).toContainEqual({ kind: "rejected", reason: "busy" });
    await Promise.all(turns.map((turn) => settle(turn)));
  });

  test("enforces the configured global cap in a 50-user burst", async () => {
    const crowd = actors.slice(12);
    const results = await Promise.all(crowd.map((actor) => claim(actor, { globalLimit: 12 })));
    const turns = results.filter((result) => result.kind === "accepted");
    expect(turns).toHaveLength(12);
    expect(
      results.filter((result) => result.kind === "rejected" && result.reason === "busy"),
    ).toHaveLength(38);
    await Promise.all(turns.map((turn) => settle(turn, "busy", 0)));
  });

  test("reserves across simultaneous admissions, then reconciles reported usage once", async () => {
    const actor = actors[2];
    const results = await Promise.all(
      actor.conversations
        .slice(0, 2)
        .map((conversationId) => claim(actor, { conversationId, dailyLimit: 150 })),
    );
    const turns = results.filter((result) => result.kind === "accepted");
    expect(turns).toHaveLength(1);
    expect(results).toContainEqual({ kind: "rejected", reason: "token_budget" });
    await settle(turns[0], "complete", 25);
    await settle(turns[0], "complete", 0);
    const admitted = accepted(await claim(actor, { dailyLimit: 150 }));
    await settle(admitted, "cancelled", null);
    expect(await claim(actor, { dailyLimit: 150 })).toEqual({
      kind: "rejected",
      reason: "token_budget",
    });
    const actuals = await pool.query(
      "select actual_tokens from cusis.turns where owner_id = $1 order by actual_tokens nulls last",
      [actor.id],
    );
    expect(actuals.rows).toEqual([{ actual_tokens: 25 }, { actual_tokens: null }]);
  });

  test("expires stale leases, preserves their reservation and fences proposals from late workers", async () => {
    const actor = actors[3];
    const requestId = randomUUID();
    const old = accepted(await claim(actor, { requestId }));
    await pool.query(
      "update cusis.turns set expires_at = clock_timestamp() - interval '1 second' where id = $1",
      [old.turnId],
    );
    expect(await claim(actor, { requestId, allowNew: false })).toEqual({
      kind: "replay",
      receipt: { turnId: old.turnId, status: "expired" },
    });
    const replacement = accepted(await claim(actor, { dailyLimit: 200 }));
    expect(
      await settle(old, "approval_required", 5, { tool: "update_profile", arguments: profile }),
    ).toEqual({ turnId: old.turnId, status: "expired" });
    await settle(replacement, "complete", 40);
    expect(await claim(actor, { dailyLimit: 200 })).toEqual({
      kind: "rejected",
      reason: "token_budget",
    });
  });

  test("keeps exact profile arguments pending and applies once under simultaneous approvals", async () => {
    const [actor, stranger] = actors.slice(4, 6);
    const requestId = randomUUID();
    const turn = accepted(await claim(actor, { requestId }));
    const proposal = { tool: "update_profile", arguments: profile } as const;
    const receipt = await settle(turn, "approval_required", 50, proposal);
    const id = proposalId(receipt);
    expect(await claim(actor, { requestId, allowNew: false })).toEqual({
      kind: "replay",
      receipt,
      proposal,
    });
    expect(await consent(actor.id, true)).toBe(true);
    expect(await decide(stranger, id)).toBe("not_found");
    expect(await decide(actor, id, true, actor.conversations[1])).toBe("not_found");
    expect(
      (
        await pool.query("select revision,profile from cusis.planner_state where owner_id=$1", [
          actor.id,
        ])
      ).rows,
    ).toEqual([{ revision: "0", profile: null }]);
    const decisions = await Promise.all(Array.from({ length: 8 }, () => decide(actor, id)));
    expect(decisions).toEqual(Array(8).fill("applied"));
    expect(
      (
        await pool.query("select revision,profile from cusis.planner_state where owner_id=$1", [
          actor.id,
        ])
      ).rows,
    ).toEqual([{ revision: "1", profile }]);
  });

  test("denial is final and a newer approved state invalidates earlier proposals", async () => {
    const actor = actors[6];
    const prop: Proposal = { tool: "set_constraints", arguments: constraints };
    const first = await settle(accepted(await claim(actor)), "approval_required", 20, prop);
    const second = await settle(accepted(await claim(actor)), "approval_required", 20, prop);
    const third = await settle(accepted(await claim(actor)), "approval_required", 20, prop);
    expect(await decide(actor, proposalId(first), false)).toBe("denied");
    expect(await decide(actor, proposalId(first))).toBe("denied");
    expect(await decide(actor, proposalId(second))).toBe("applied");
    expect(await decide(actor, proposalId(third))).toBe("stale");
  });

  test("refuses expired proposals and proposals from a revoked consent grant", async () => {
    const actor = actors[7];
    const prop: Proposal = { tool: "set_constraints", arguments: constraints };
    const first = await settle(accepted(await claim(actor)), "approval_required", 20, prop);
    await pool.query(
      "update cusis.write_proposals set expires_at = now() - interval '1 second' where id=$1",
      [first.proposalId],
    );
    expect(await decide(actor, proposalId(first))).toBe("stale");
    const second = await settle(accepted(await claim(actor)), "approval_required", 20, prop);
    const third = accepted(await claim(actor));
    await consent(actor.id, false);
    await consent(actor.id, true);
    expect(await decide(actor, proposalId(second))).toBe("consent_required");
    expect(await settle(third, "approval_required", 20, prop)).toEqual({
      turnId: third.turnId,
      status: "cancelled",
    });
  });

  test("saves an approved server result once and leaves its pinned snapshot on the turn", async () => {
    const actor = actors[8];
    const resultId = randomUUID();
    const proposal: Proposal = {
      tool: "save_plan",
      arguments: { resultId },
      plan: {
        tool: "solve_term",
        resultId,
        data: { status: "solved", timetables: [], searchComplete: true },
      },
    };
    const turn = accepted(await claim(actor));
    const receipt = await settle(turn, "approval_required", 100, proposal);
    expect(
      (
        await pool.query("select * from cusis.saved_plans where proposal_id=$1", [
          receipt.proposalId,
        ])
      ).rowCount,
    ).toBe(0);
    expect(await decide(actor, proposalId(receipt))).toBe("applied");
    expect(await decide(actor, proposalId(receipt))).toBe("applied");
    expect(
      (
        await pool.query(
          "select p.plan,t.snapshot_id from cusis.saved_plans s join cusis.write_proposals p on p.id=s.proposal_id join cusis.turns t on t.id=p.turn_id where s.proposal_id=$1",
          [receipt.proposalId],
        )
      ).rows,
    ).toEqual([{ plan: proposal.plan, snapshot_id: snapshot }]);
  });
});
