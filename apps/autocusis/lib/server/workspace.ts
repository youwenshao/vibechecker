import type { SupabaseClient } from "@supabase/supabase-js";
import type { z } from "zod";
import { createAutoCusisAgent } from "../agent/index.ts";
import { supabasePlanner } from "../agent/supabase.ts";
import type { Constraints, Profile, Viewer } from "../agent/types.ts";
import {
  type HistoryTurn,
  type Pending,
  type Workspace,
  type plannerAction,
  withoutConstraint,
} from "../planner-contract.ts";
import { decryptTurn, encryptTurn, type HistoryEnvelope } from "./envelope.ts";
import { consentVersion } from "./provider.ts";

const pageSize = 20;
type Row = {
  turn_id: string;
  ordinal: number | string;
  created_at: string;
  envelope: HistoryEnvelope;
};
type PlannerState = { revision: number; profile: Profile | null; constraints: Constraints | null };
type Snapshot = { snapshot_id: string; snapshots: { scraped_at: string } };
const conversations = (db: ReturnType<SupabaseClient["schema"]>, owner: string) =>
  db
    .from("conversations")
    .select("id,created_at,expires_at")
    .eq("owner_id", owner)
    .is("deleted_at", null)
    .gt("expires_at", new Date().toISOString());

function dataOf<T>(response: { data: unknown; error: unknown }): T {
  if (response.error) throw new Error("Planner data unavailable");
  return response.data as T;
}
export function workspaceData(client: SupabaseClient) {
  const db = client.schema("cusis");
  const version = consentVersion();
  async function currentSnapshot() {
    return dataOf<Snapshot | null>(
      await db.from("current_snapshot").select("snapshot_id,snapshots(scraped_at)").maybeSingle(),
    );
  }
  async function owns(owner: string, conversation: string) {
    return Boolean(dataOf(await conversations(db, owner).eq("id", conversation).maybeSingle()));
  }
  async function history(owner: string, conversation: string, limit = pageSize, before?: string) {
    const query = db
      .from("encrypted_turns")
      .select("turn_id,ordinal,created_at,envelope")
      .eq("owner_id", owner)
      .eq("conversation_id", conversation)
      .order("ordinal", { ascending: false })
      .limit(limit + 1);
    if (before) query.lt("ordinal", before);
    const rows = dataOf<Row[]>(await query);
    const previous = rows.length > limit ? String(rows[limit - 1].ordinal) : null;
    const turns: HistoryTurn[] = rows
      .slice(0, limit)
      .reverse()
      .map((row) => ({
        id: row.turn_id,
        at: row.created_at,
        cursor: String(row.ordinal),
        ...decryptTurn(row.envelope, { owner, conversation, turn: row.turn_id }),
      }));
    return { turns, previous };
  }
  async function plannerState(owner: string) {
    return dataOf<PlannerState | null>(
      await db
        .from("planner_state")
        .select("revision,profile,constraints")
        .eq("owner_id", owner)
        .maybeSingle(),
    );
  }
  async function view(
    owner: string | undefined,
    target?: string,
    before?: string,
  ): Promise<Workspace | null> {
    const base: Workspace = {
      signedIn: Boolean(owner),
      consent: false,
      consentVersion: version,
      catalog: null,
      conversations: [],
      activeId: null,
      turns: [],
      previous: null,
      pending: [],
      profile: null,
      constraints: null,
    };
    const snapshot = currentSnapshot();
    if (!owner) {
      const current = await snapshot;
      return { ...base, catalog: current ? { date: current.snapshots.scraped_at } : null };
    }
    const [current, consent, entries, state] = await Promise.all([
      snapshot,
      db
        .from("agent_consents")
        .select("version")
        .eq("owner_id", owner)
        .eq("version", version)
        .maybeSingle(),
      conversations(db, owner).order("created_at", { ascending: false }),
      plannerState(owner),
    ]);
    const list = dataOf<Workspace["conversations"]>(entries);
    // Loading an older conversation still works if it falls outside the default REST list.
    if (target && !list.some(({ id }) => id === target) && !(await owns(owner, target)))
      return null;
    const activeId = target ?? list[0]?.id ?? null;
    const [page, pending] = activeId
      ? await Promise.all([
          history(owner, activeId, pageSize, before),
          db
            .rpc("list_pending_proposals", {
              p_owner: owner,
              p_conversation: activeId,
              p_consent: version,
            })
            .then((result) => dataOf<Pending[]>(result)),
        ])
      : [{ turns: [], previous: null }, []];
    return {
      ...base,
      ...page,
      activeId,
      pending,
      conversations: list,
      consent: Boolean(dataOf(consent)),
      catalog: current ? { date: current.snapshots.scraped_at } : null,
      profile: state?.profile ?? null,
      constraints: state?.constraints ?? null,
    };
  }

  async function mutate(viewer: Viewer, request: Request, action: z.infer<typeof plannerAction>) {
    const owner = viewer.id;
    if (action.action === "conversation") {
      const row = dataOf<{ id: string }>(
        await db.from("conversations").insert({ owner_id: owner }).select("id").single(),
      );
      return { id: row.id };
    }
    if (action.action === "consent") {
      if (action.version !== version) return { error: "consent_required" };
      dataOf(
        await db.rpc("set_agent_consent", {
          p_owner: owner,
          p_version: version,
          p_accepted: action.accepted,
        }),
      );
      return { accepted: action.accepted };
    }
    if (action.action === "deleteHistory") {
      dataOf(
        await db.rpc("delete_conversation_history", {
          p_owner: owner,
          p_conversation: action.conversationId,
        }),
      );
      return { deleted: true };
    }
    if (action.action === "deleteProfile") {
      dataOf(await db.rpc("delete_planner_profile", { p_owner: owner }));
      return { deleted: true };
    }
    if (action.action === "decide") {
      const { data, error } = await db.rpc("decide_proposal", {
        p_owner: owner,
        p_conversation: action.conversationId,
        p_proposal: action.proposalId,
        p_consent: version,
        p_approved: action.approved,
      });
      if (error) throw new Error("Approval unavailable");
      return { decision: data as string };
    }
    const [state, snapshot, canWrite] = await Promise.all([
      plannerState(owner),
      currentSnapshot(),
      owns(owner, action.conversationId),
    ]);
    if (!canWrite) return { error: "forbidden" };
    if (!snapshot) return { error: "catalog_unavailable" };
    let entry:
      | Omit<Extract<Pending, { tool: "update_profile" }>, "id">
      | Omit<Extract<Pending, { tool: "set_constraints" }>, "id">;
    if (action.action === "profile") {
      const { completed, ...profile } = action.profile;
      const codes = [...new Set(completed.map(({ code }) => code))];
      if (codes.length !== completed.length) return { error: "invalid_courses" };
      const catalog = supabasePlanner(client).catalog;
      const courses = new Map(
        (await catalog.courses(snapshot.snapshot_id, { codes }, request.signal)).map((course) => [
          course.code,
          course,
        ]),
      );
      const recorded = new Map(
        state?.profile?.completed.map((course) => [course.code, course.termCode]),
      );
      const validated: Profile["completed"] = [];
      for (const { code, units } of completed) {
        const course = courses.get(code);
        const amount =
          units ?? (course && course.units.min === course.units.max ? course.units.min : null);
        if (!course || amount === null || amount < course.units.min || amount > course.units.max)
          return { error: "invalid_courses" };
        validated.push({ code, units: amount, termCode: recorded.get(code) ?? "" });
      }
      entry = { tool: "update_profile", arguments: { ...profile, completed: validated } };
    } else {
      const next = state?.constraints && withoutConstraint(state.constraints, action.key);
      if (!next) return { error: "stale" };
      entry = { tool: "set_constraints", arguments: next };
    }
    const id = dataOf<string | null>(
      await db.rpc("stage_manual_proposal", {
        p_owner: owner,
        p_conversation: action.conversationId,
        p_request: action.requestId,
        p_snapshot: snapshot.snapshot_id,
        p_revision: state?.revision ?? 0,
        p_consent: version,
        p_tool: entry.tool,
        p_arguments: entry.arguments,
      }),
    );
    return id ? { proposal: { id, ...entry } } : { error: "stale" };
  }

  return {
    owns,
    history,
    view,
    mutate,
    agent: (viewer: Viewer) =>
      createAutoCusisAgent({ client, authenticate: async () => viewer, sealHistory: encryptTurn }),
  };
}
