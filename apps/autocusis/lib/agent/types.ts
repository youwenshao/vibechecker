import type { Course } from "@vibechecker/cusis-catalog";
import type { AuditItem, AuditReport, DegreePlan, TermResult } from "@vibechecker/cusis-solver";
import type { z } from "zod";
import type { HistoryEnvelope } from "../server/envelope.ts";
import type { constraints, profile } from "./schema.ts";

export type Profile = z.infer<typeof profile>;
export type Constraints = z.infer<typeof constraints>;
export type Viewer = { id: string; identifiers?: readonly string[] };
export type Conversation = {
  id: string;
  request: Request;
  locale?: "en" | "zh-HK";
  /** Recent messages from the server's conversation history. */
  history?: readonly { role: "user" | "assistant"; content: string }[];
};
export type CourseHit = Pick<Course, "code" | "subject" | "title" | "units">;
export interface Catalog {
  search(snapshot: string, query: string, signal: AbortSignal): Promise<CourseHit[]>;
  termCodes(snapshot: string, codes: readonly string[], signal: AbortSignal): Promise<string[]>;
  courses(
    snapshot: string,
    options: { codes?: readonly string[]; terms?: readonly string[]; allOfferings?: boolean },
    signal: AbortSignal,
  ): Promise<Course[]>;
}
export type ToolResult =
  | { tool: "search_courses"; data: CourseHit[] }
  | { tool: "get_course"; data: Course }
  | { tool: "solve_term"; data: TermResult; resultId?: string }
  | { tool: "plan_degree"; data: DegreePlan; resultId: string }
  | { tool: "audit_progress"; data: AuditReport }
  | { tool: "explain_requirement"; data: AuditItem };
export type SavedPlan =
  | Extract<ToolResult, { tool: "plan_degree" }>
  | { tool: "solve_term"; data: Extract<TermResult, { status: "solved" }>; resultId: string };
export type Proposal =
  | { tool: "update_profile"; arguments: Profile }
  | { tool: "set_constraints"; arguments: Constraints }
  | { tool: "save_plan"; arguments: { resultId: string }; plan: SavedPlan };
export type ReceiptStatus =
  | "active"
  | "complete"
  | "approval_required"
  | "busy"
  | "cancelled"
  | "failed"
  | "expired";
export type Settlement = Exclude<ReceiptStatus, "active" | "expired">;
export type Receipt = { turnId: string; status: ReceiptStatus; proposalId?: string };
export type Rejection =
  | "invalid_input"
  | "forbidden"
  | "sign_in_required"
  | "consent_required"
  | "turnstile_required"
  | "turn_in_progress"
  | "busy"
  | "token_budget"
  | "catalog_unavailable"
  | "unavailable";
export type Claim =
  | {
      kind: "accepted";
      turnId: string;
      lease: string;
      snapshot: string;
      profile: Profile | null;
      constraints: Constraints | null;
    }
  | { kind: "replay"; receipt: Receipt; proposal?: Proposal }
  | { kind: "missing" }
  | { kind: "rejected"; reason: Rejection };
export type ClaimInput = {
  owner: string;
  conversationId: string;
  requestId: string;
  consentVersion: string;
  leaseSeconds: number;
  globalLimit: number;
  reserve: number;
  dailyLimit: number;
  allowNew: boolean;
};
export type ApprovalStatus = "applied" | "denied" | "stale" | "not_found" | "consent_required";
export interface TurnStore {
  claim(input: ClaimInput): Promise<Claim>;
  settle(input: {
    turnId: string;
    lease: string;
    status: Settlement;
    actualTokens: number | null;
    proposal?: Proposal;
    encryptedHistory?: HistoryEnvelope;
  }): Promise<Receipt>;
  decide(input: {
    owner: string;
    conversationId: string;
    proposalId: string;
    consentVersion: string;
    approved: boolean;
  }): Promise<ApprovalStatus>;
}
export type VerifiedText = {
  text: string;
  references: { code: string; start: number; end: number; known: boolean }[];
  unknownCodes: string[];
};
export type TurnEvent =
  | { type: "rejected"; reason: Rejection; httpStatus: number }
  | { type: "started"; turnId: string; snapshot: string }
  | { type: "result"; result: ToolResult }
  | ({ type: "text" } & VerifiedText)
  | {
      type: "approval";
      proposalId: string;
      tool: Proposal["tool"];
      arguments: Proposal["arguments"];
    }
  | { type: "done"; receipt: Receipt; replay: boolean };
