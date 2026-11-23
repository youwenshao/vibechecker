import { z } from "zod";

export const SubjectCode = z.string().regex(/^[A-Z][A-Z0-9_]{1,11}$/);
const text = z.string();
const unsignedInt = z
  .string()
  .regex(/^\d+$/)
  .transform(Number)
  .pipe(z.int().nonnegative().max(2147483647));

export const UpstreamMeeting = z.object({
  time: text,
  dates: text,
  location: text,
  instructor: text,
});

const availability = z.object({
  capacity: unsignedInt,
  enrolled: unsignedInt,
  waitlist_capacity: unsignedInt,
  waitlist_total: unsignedInt,
  available_seats: unsignedInt,
  status: z.enum(["Open", "Closed", "Wait List"]),
});

export const UpstreamSection = z.object({
  section: text,
  meetings: z.array(UpstreamMeeting),
  availability,
  class_attributes: text.optional(),
  enrollment_requirement: text.optional(),
});

const term = z.object({
  term_code: text.regex(/^\d{4}$/),
  term_name: text.regex(/^\d{4}-\d{2} .+$/),
  schedule: z.array(UpstreamSection),
});

const course = z.object({
  subject: SubjectCode,
  course_code: text.regex(/^(?:\d{4}[A-Z]?|EXEMPT)$/),
  title: text.trim().min(1),
  credits: text.regex(/^\d+(?:\.\d{1,2})?(?:\s*-\s*\d+(?:\.\d{1,2})?)?$/),
  description: text.optional(),
  academic_career: text.optional(),
  enrollment_requirement: text.optional(),
  terms: z.array(term),
});

export const UpstreamCatalog = z
  .object({
    metadata: z.object({
      schema_version: z.literal(3),
      subject: SubjectCode,
      subject_title: text,
      total_courses: z.int().nonnegative(),
    }),
    courses: z.array(course),
  })
  .superRefine(({ metadata, courses }, ctx) => {
    if (courses.length !== metadata.total_courses) {
      ctx.addIssue({
        code: "custom",
        path: ["courses"],
        message: "Catalog course count differs from metadata",
      });
    }
    courses.forEach((entry, index) => {
      if (entry.subject !== metadata.subject) {
        ctx.addIssue({
          code: "custom",
          path: ["courses", index, "subject"],
          message: "Course subject differs from metadata",
        });
      }
    });
  });
