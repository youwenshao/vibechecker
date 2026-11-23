import type { z } from "zod";
import { type Meeting, normalizeMeeting } from "./meeting.ts";
import { parseRequirement, type Requirement } from "./requirements.ts";
import { UpstreamCatalog, type UpstreamSection } from "./upstream.ts";

type Requirements = { source: string; rule: Requirement } | null;

export type Section = {
  label: string;
  component: string;
  classNumber: string;
  cohort: string | null;
  pairing: "known" | "manual";
  attributes: string;
  requirements: Requirements;
  availability: {
    capacity: number;
    enrolled: number;
    waitlistCapacity: number;
    waitlistTotal: number;
    availableSeats: number;
    status: "Open" | "Closed" | "Wait List";
  };
  meetings: Meeting[];
};

export type Offering = {
  termCode: string;
  termName: string;
  academicYear: number;
  sections: Section[];
};

export type Course = {
  code: string;
  subject: string;
  title: string;
  description: string;
  academicCareer: string;
  units: { min: number; max: number };
  requirements: Requirements;
  offerings: Offering[];
};

export type SubjectCatalog = {
  subject: string;
  title: string;
  courses: Course[];
};

function requirements(source = ""): Requirements {
  const rule = parseRequirement(source);
  return rule ? { source, rule } : null;
}

function section(raw: z.output<typeof UpstreamSection>, year: number): Section {
  const match = raw.section.match(/^([A-Z0-9-]+)-([A-Z]{2,4})\s+\((\d+)\)$/);
  if (!match) throw new Error("Invalid section label " + raw.section);
  const [, label, component, classNumber] = match;
  const seats = raw.availability;
  return {
    label: label!,
    component: component!,
    classNumber: classNumber!,
    cohort: null,
    pairing: "manual",
    attributes: raw.class_attributes ?? "",
    requirements: requirements(raw.enrollment_requirement),
    availability: {
      capacity: seats.capacity,
      enrolled: seats.enrolled,
      waitlistCapacity: seats.waitlist_capacity,
      waitlistTotal: seats.waitlist_total,
      availableSeats: seats.available_seats,
      status: seats.status,
    },
    meetings: raw.meetings.map((meeting) => normalizeMeeting(meeting, year)),
  };
}

function assignCohorts(sections: Section[]) {
  const components = new Set(sections.map((section) => section.component));
  const lectures = new Set(
    sections.filter((section) => section.component === "LEC").map((section) => section.label),
  );
  for (const section of sections) {
    if (section.component === "LEC") {
      section.cohort = section.label;
      section.pairing = "known";
    } else if (components.size === 1) {
      section.pairing = "known";
    } else {
      // The component group suffix (A + T01, CB + L01, or "-" + T01) follows the lecture's full label.
      const parent = section.label.match(/^(.+?)[A-Z]\d+$/)?.[1];
      if (parent && lectures.has(parent)) {
        section.cohort = parent;
        section.pairing = "known";
      }
    }
  }
}

export function normalizeCatalog(input: unknown): SubjectCatalog {
  const { metadata, courses } = UpstreamCatalog.parse(input);
  return {
    subject: metadata.subject,
    title: metadata.subject_title,
    courses: courses.map((raw) => {
      const code = raw.subject + raw.course_code;
      const [min, max = min] = raw.credits.split("-").map(Number);
      if (
        min === undefined ||
        max === undefined ||
        !Number.isFinite(max) ||
        min > max ||
        max > 999.99
      ) {
        throw new Error("Invalid unit range for " + code);
      }
      return {
        code,
        subject: raw.subject,
        title: raw.title,
        description: raw.description ?? "",
        academicCareer: raw.academic_career ?? "",
        units: { min, max },
        requirements: requirements(raw.enrollment_requirement),
        offerings: raw.terms.map((term) => {
          const academicYear = Number(term.term_name.slice(0, 4));
          if (
            academicYear < 2000 ||
            (academicYear + 1) % 100 !== Number(term.term_name.slice(5, 7))
          ) {
            throw new Error("Invalid academic year for " + code + " " + term.term_name);
          }
          const sections = term.schedule.map((raw) => section(raw, academicYear));
          assignCohorts(sections);
          return { termCode: term.term_code, termName: term.term_name, academicYear, sections };
        }),
      };
    }),
  };
}
