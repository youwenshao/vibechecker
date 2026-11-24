import type { SupabaseClient } from "@supabase/supabase-js";
import type { Course, Meeting, Offering, Section } from "@vibechecker/cusis-catalog";
import type { ApprovalStatus, Catalog, Claim, ClaimInput, Receipt, TurnStore } from "./types.ts";

type CourseRow = {
  code: string;
  subject: string;
  title: string;
  description: string;
  academic_career: string;
  units_min: number;
  units_max: number;
  requirements: Course["requirements"];
  offerings?: OfferingRow[];
};
type OfferingRow = {
  term_code: string;
  term_name: string;
  academic_year: number;
  sections: SectionRow[];
};
type SectionRow = {
  label: string;
  component: string;
  class_number: string;
  cohort: string | null;
  pairing: Section["pairing"];
  attributes: string;
  requirements: Section["requirements"];
  capacity: number;
  enrolled: number;
  waitlist_capacity: number;
  waitlist_total: number;
  available_seats: number;
  availability_status: Section["availability"]["status"];
  meetings: MeetingRow[];
};
type MeetingRow = {
  location: string;
  instructor: string;
  source_time: string;
  source_dates: string;
} & (
  | { manual_reason: Extract<Meeting, { kind: "manual" }>["reason"] }
  | {
      manual_reason: null;
      weekday: number;
      start_minute: number;
      end_minute: number;
      dates: string[];
    }
);

function meeting(row: MeetingRow): Meeting {
  const source = {
    location: row.location,
    instructor: row.instructor,
    sourceTime: row.source_time,
    sourceDates: row.source_dates,
  };
  return row.manual_reason
    ? { ...source, kind: "manual", reason: row.manual_reason }
    : {
        ...source,
        kind: "scheduled",
        weekday: row.weekday,
        startMinute: row.start_minute,
        endMinute: row.end_minute,
        dates: row.dates,
      };
}
function section(row: SectionRow): Section {
  return {
    label: row.label,
    component: row.component,
    classNumber: row.class_number,
    cohort: row.cohort,
    pairing: row.pairing,
    attributes: row.attributes,
    requirements: row.requirements,
    availability: {
      capacity: row.capacity,
      enrolled: row.enrolled,
      waitlistCapacity: row.waitlist_capacity,
      waitlistTotal: row.waitlist_total,
      availableSeats: row.available_seats,
      status: row.availability_status,
    },
    meetings: row.meetings.map(meeting),
  };
}
function offering(row: OfferingRow): Offering {
  return {
    termCode: row.term_code,
    termName: row.term_name,
    academicYear: row.academic_year,
    sections: row.sections.map(section),
  };
}
function course(row: CourseRow): Course {
  return {
    code: row.code,
    subject: row.subject,
    title: row.title,
    units: { min: row.units_min, max: row.units_max },
    description: row.description,
    academicCareer: row.academic_career,
    requirements: row.requirements,
    offerings: row.offerings?.map(offering) ?? [],
  };
}

const card = "code,subject,title,description,academic_career,units_min,units_max,requirements";
const nested =
  "offerings(term_code,term_name,academic_year,sections(label,component,class_number,cohort,pairing,attributes,requirements,capacity,enrolled,waitlist_capacity,waitlist_total,available_seats,availability_status,meetings(location,instructor,source_time,source_dates,manual_reason,weekday,start_minute,end_minute,dates)))";

function value<T>({ data, error }: { data: unknown; error: unknown }) {
  if (error || data === null) throw new Error("Planner database unavailable");
  return data as T;
}

export function supabasePlanner(client: SupabaseClient): { store: TurnStore; catalog: Catalog } {
  const db = client.schema("cusis");
  const catalog: Catalog = {
    async search(snapshot, query, signal) {
      const rows = value<
        Pick<CourseRow, "code" | "subject" | "title" | "units_min" | "units_max">[]
      >(
        await db
          .rpc("search_courses", { p_query: query, p_snapshot_id: snapshot, p_limit: 15 })
          .abortSignal(signal),
      );
      return rows.map(({ code, subject, title, units_min, units_max }) => ({
        code,
        subject,
        title,
        units: { min: units_min, max: units_max },
      }));
    },
    async termCodes(snapshot, codes, signal) {
      const found = new Set<string>();
      let remaining = [...codes];
      while (remaining.length) {
        const rows = value<{ term_code: string }[]>(
          await db
            .from("offerings")
            .select("term_code")
            .eq("snapshot_id", snapshot)
            .in("term_code", remaining)
            .limit(remaining.length)
            .abortSignal(signal),
        );
        if (!rows.length) break;
        // A term can have many offerings. Exclude each term once we've seen it.
        for (const { term_code } of rows) found.add(term_code);
        remaining = remaining.filter((code) => !found.has(code));
      }
      return [...found];
    },
    async courses(snapshot, { codes, terms, allOfferings }, signal) {
      if (codes?.length === 0) return [];
      const includeOfferings = Boolean(allOfferings || terms?.length);
      const result: Course[] = [];
      const pageSize = 250;
      let after: string | undefined;
      do {
        const query = db
          .from("courses")
          .select(includeOfferings ? `${card},${nested}` : card)
          .eq("snapshot_id", snapshot)
          .order("code")
          .limit(pageSize)
          .abortSignal(signal);
        if (after) query.gt("code", after);
        if (codes) query.in("code", codes);
        if (includeOfferings) {
          query
            .order("term_code", { referencedTable: "offerings" })
            .order("class_number", { referencedTable: "offerings.sections" })
            .order("ordinal", { referencedTable: "offerings.sections.meetings" });
          if (terms?.length) query.in("offerings.term_code", terms);
        }
        const rows: CourseRow[] = value(await query);
        result.push(...rows.map(course));
        after = rows.length === pageSize ? rows.at(-1)?.code : undefined;
      } while (after);
      return result;
    },
  };
  const store: TurnStore = {
    async claim(input: ClaimInput) {
      return value<Claim>(
        await db.rpc("claim_turn", {
          p_owner: input.owner,
          p_conversation: input.conversationId,
          p_request: input.requestId,
          p_consent: input.consentVersion,
          p_lease_seconds: input.leaseSeconds,
          p_global_limit: input.globalLimit,
          p_reserve: input.reserve,
          p_daily_limit: input.dailyLimit,
          p_allow_new: input.allowNew,
        }),
      );
    },
    async settle(input) {
      const args = {
        p_turn: input.turnId,
        p_lease: input.lease,
        p_status: input.status,
        p_actual: input.actualTokens,
        p_proposal: input.proposal ?? null,
      };
      return value<Receipt>(
        input.encryptedHistory
          ? await db.rpc("finish_private_turn", { ...args, p_envelope: input.encryptedHistory })
          : await db.rpc("consume_tokens", args),
      );
    },
    async decide(input) {
      return value<ApprovalStatus>(
        await db.rpc("decide_proposal", {
          p_owner: input.owner,
          p_conversation: input.conversationId,
          p_proposal: input.proposalId,
          p_consent: input.consentVersion,
          p_approved: input.approved,
        }),
      );
    },
  };
  return { catalog, store };
}
