"use client";

import type {
  AuditItem,
  AuditReport,
  DegreePlan,
  TermResult,
  Timetable,
} from "@vibechecker/cusis-solver";
import { useTranslations } from "next-intl";
import { useId, useState } from "react";
import type { Constraints, SavedPlan, ToolResult, VerifiedText } from "../lib/agent/types.ts";
import { constraintKeys } from "../lib/planner-contract.ts";

type Translate = ReturnType<typeof useTranslations>;
type Tab = "timetable" | "terms" | "audit";
const tabNames: Tab[] = ["timetable", "terms", "audit"];
export const clockTime = (minutes: number) =>
  `${String(Math.floor(minutes / 60)).padStart(2, "0")}:${String(minutes % 60).padStart(2, "0")}`;

function constraintLabel(t: Translate, value: Constraints, key: string) {
  if (key.startsWith("day-")) return t("daysOff", { day: t(`weekday${key.slice(4)}`) });
  if (key.startsWith("blocked-")) {
    const block = value.blocked[Number(key.slice(8))];
    return t("blocked", {
      day: t(`weekday${block.weekday}`),
      start: clockTime(block.startMinute),
      end: clockTime(block.endMinute),
    });
  }
  switch (key) {
    case "maxDailyMinutes":
      return t(key, { minutes: value.maxDailyMinutes });
    case "earlyWeight":
      return t(key, { weight: value.earlyWeight, time: clockTime(value.earlyBefore) });
    case "lateWeight":
      return t(key, { weight: value.lateWeight, time: clockTime(value.lateAfter) });
    case "dayWeight":
      return t(key, { weight: value.dayWeight });
    default:
      return t("openSeats");
  }
}
export function ConstraintList({
  value,
  remove,
  disabled,
}: {
  value: Constraints | null;
  remove?: (key: string) => void;
  disabled?: boolean;
}) {
  const t = useTranslations();
  const keys = value ? [...new Set(constraintKeys(value))] : [];
  if (!value || !keys.length) return <p className="quiet">{t("none")}</p>;
  return (
    <ul className="chips">
      {keys.map((key) => {
        const label = constraintLabel(t, value, key);
        return (
          <li key={key}>
            {remove ? (
              <button
                type="button"
                disabled={disabled}
                className="chip"
                aria-label={t("remove", { name: label })}
                onClick={() => remove(key)}
              >
                {label} <span aria-hidden="true">×</span>
              </button>
            ) : (
              <span className="chip">{label}</span>
            )}
          </li>
        );
      })}
    </ul>
  );
}

export function VerifiedReply({ reply }: { reply: VerifiedText }) {
  const t = useTranslations();
  const pieces = [];
  let cursor = 0;
  for (const ref of reply.references) {
    pieces.push(reply.text.slice(cursor, ref.start));
    const label = reply.text.slice(ref.start, ref.end);
    pieces.push(
      ref.known ? (
        <code key={ref.start}>{label}</code>
      ) : (
        <mark key={ref.start} className="unknown-code">
          {label} <span>({t("unverified")})</span>
        </mark>
      ),
    );
    cursor = ref.end;
  }
  pieces.push(reply.text.slice(cursor));
  return <p className="message-text">{pieces}</p>;
}

export function CatalogResults({ results }: { results: ToolResult[] }) {
  const t = useTranslations();
  const complete = results
    .filter((result) => result.tool === "get_course")
    .map((result) => result.data);
  const requirements = new Map(complete.map((course) => [course.code, course.requirements]));
  const matches = results
    .filter((result) => result.tool === "search_courses")
    .flatMap((result) => result.data);
  const catalog = new Map([...matches, ...complete].map((course) => [course.code, course]));
  if (!results.some(({ tool }) => tool === "get_course" || tool === "search_courses")) return null;
  return (
    <details className="catalog-results">
      <summary>{t("explanations")}</summary>
      {catalog.size ? (
        <ul>
          {[...catalog.values()].map((course) => (
            <li key={course.code}>
              <code>{course.code}</code> {course.title} ·{" "}
              {course.units.min === course.units.max
                ? t("units", { value: course.units.min })
                : t("unitsRange", { min: course.units.min, max: course.units.max })}
              {requirements.get(course.code) ? (
                <p>{requirements.get(course.code)?.source}</p>
              ) : null}
            </li>
          ))}
        </ul>
      ) : (
        <p>{t("noMatches")}</p>
      )}
    </details>
  );
}

type MeetingRow = {
  day: number;
  start: number;
  end: number;
  code: string;
  section: string;
  place: string;
  key: string;
};
function meetingRows(schedule: Timetable): MeetingRow[] {
  return schedule.courses
    .flatMap((course) =>
      course.sections.flatMap((section) => {
        if (!section.meetings.length)
          return [
            {
              day: 0,
              start: 0,
              end: 0,
              code: course.code,
              section: section.label,
              place: "",
              key: `${course.code}-${section.classNumber}`,
            },
          ];
        return section.meetings.map((meeting, index) => ({
          day: meeting.kind === "scheduled" ? meeting.weekday : 0,
          start: meeting.kind === "scheduled" ? meeting.startMinute : 0,
          end: meeting.kind === "scheduled" ? meeting.endMinute : 0,
          code: course.code,
          section: section.label,
          place: meeting.location,
          key: `${course.code}-${section.classNumber}-${index}`,
        }));
      }),
    )
    .sort(
      (a, b) => (a.day || 8) - (b.day || 8) || a.start - b.start || a.code.localeCompare(b.code),
    );
}

function TimetableView({ result }: { result: TermResult }) {
  const t = useTranslations();
  const optionId = useId();
  const [option, setOption] = useState(0);
  if (result.status === "infeasible")
    return (
      <div className="plan-result">
        <p className="result-note">{t("noFeasible")}</p>
        <ul>
          {result.conflict
            .filter((conflict) => conflict.kind === "course")
            .map(({ code }) => (
              <li key={code}>
                <code>{code}</code>
              </li>
            ))}
        </ul>
      </div>
    );
  if (result.status === "manual-review")
    return (
      <div className="plan-result">
        <p className="result-note">{t("manual")}</p>
        <ul>
          {result.courses.map((code) => (
            <li key={code}>
              <code>{code}</code>
            </li>
          ))}
        </ul>
      </div>
    );
  if (result.status === "search-limit") return <p className="result-note">{t("searchLimit")}</p>;
  const schedule = result.timetables[option] ?? result.timetables[0];
  if (!schedule) return <p className="result-note">{t("noTimetable")}</p>;
  return (
    <div className="plan-result">
      {result.timetables.length > 1 ? (
        <div className="select-row">
          <label htmlFor={optionId}>{t("alternative")}</label>
          <select
            id={optionId}
            value={option}
            onChange={(event) => setOption(Number(event.target.value))}
          >
            {result.timetables.map((schedule, index) => (
              <option
                value={index}
                key={schedule.courses
                  .flatMap(({ code, sections, units }) =>
                    sections.map(({ classNumber }) => `${code}-${classNumber}-${units}`),
                  )
                  .join("/")}
              >
                {t("alternativeN", { number: index + 1 })}
              </option>
            ))}
          </select>
        </div>
      ) : null}
      {!result.searchComplete ? <p className="quiet">{t("searchLimit")}</p> : null}
      {/* biome-ignore lint/a11y/noNoninteractiveTabindex: The overflow region needs keyboard focus for scrolling. */}
      <section className="table-scroll" aria-label={t("timetable")} tabIndex={0}>
        <table>
          <caption className="sr-only">{t("timetable")}</caption>
          <thead>
            <tr>
              {["weekday", "time", "course", "section", "location"].map((key) => (
                <th scope="col" key={key}>
                  {t(key)}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {meetingRows(schedule).map((row) => (
              <tr key={row.key}>
                <td>{row.day ? t(`weekday${row.day}`) : "—"}</td>
                <td>
                  {row.day ? `${clockTime(row.start)}–${clockTime(row.end)}` : t("unscheduled")}
                </td>
                <td>
                  <code>{row.code}</code>
                </td>
                <td>{row.section}</td>
                <td>{row.place || "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    </div>
  );
}

function TermsView({ plan }: { plan: DegreePlan }) {
  const t = useTranslations();
  return (
    <div className="plan-result">
      <p className="result-note">
        {t(plan.status)}
        {plan.audit.draftRules ? ` · ${t("draft")}` : ""}
      </p>
      <ol className="term-list">
        {plan.terms.map(({ term, units, courses }) => (
          <li key={term.code}>
            <h3>
              {term.academicYear} · {t(term.session)} <span>{t("units", { value: units })}</span>
            </h3>
            <ul>
              {courses.map((course) => (
                <li key={course.code}>
                  <code>{course.code}</code>
                  <span className="tone">{t(course.offering)}</span>
                </li>
              ))}
            </ul>
          </li>
        ))}
      </ol>
    </div>
  );
}
export function PlanPreview({ plan }: { plan: SavedPlan }) {
  return plan.tool === "solve_term" ? (
    <TimetableView result={plan.data} />
  ) : (
    <TermsView plan={plan.data} />
  );
}
function Requirement({ item }: { item: AuditItem }) {
  const t = useTranslations();
  const state = item.status === "at-risk" ? "atRisk" : item.status;
  return (
    <li className="requirement">
      <details open={item.children.length > 0}>
        <summary>
          <span>{item.title}</span>
          <span className="tone">{t(state)}</span>
        </summary>
        {item.remainingUnits !== undefined ? (
          <p>
            {t("units", { value: item.remainingUnits })} · {t("remaining")}
          </p>
        ) : null}
        {item.credits.length ? (
          <p>
            {item.credits.map(({ code }) => (
              <code key={code}>{code} </code>
            ))}
          </p>
        ) : null}
        {item.note ? <p>{item.note}</p> : null}
        <a href={item.source.url}>{t("source")}</a>
        {item.children.length ? (
          <ul>
            {item.children.map((child) => (
              <Requirement item={child} key={child.id} />
            ))}
          </ul>
        ) : null}
      </details>
    </li>
  );
}
function AuditView({ audit, item }: { audit?: AuditReport; item?: AuditItem }) {
  const t = useTranslations();
  const items = item ? [item] : (audit?.items ?? []);
  return (
    <div className="plan-result">
      {audit?.draftRules ? <p className="result-note">{t("draft")}</p> : null}
      <ul className="requirement-list">
        {items.map((entry) => (
          <Requirement key={entry.id} item={entry} />
        ))}
      </ul>
    </div>
  );
}
function EmptyPlan({ tab }: { tab: Tab }) {
  const t = useTranslations();
  const label = { timetable: "noTimetable", terms: "noTerms", audit: "noAudit" }[tab];
  return (
    <div className="plan-empty">
      <div className="empty-grid" aria-hidden="true">
        <i />
        <i />
        <i />
        <i />
        <i />
        <i />
      </div>
      <p>{t(label)}</p>
    </div>
  );
}

export function PlanPanel({
  results,
  constraints,
  remove,
  readOnly,
}: {
  results: ToolResult[];
  constraints: Constraints | null;
  remove: (key: string) => void;
  readOnly: boolean;
}) {
  const t = useTranslations();
  const [selection, select] = useState<Tab | null>(null);
  const newest = results.at(-1)?.tool;
  const tab =
    selection ??
    (newest === "plan_degree"
      ? "terms"
      : newest === "audit_progress" || newest === "explain_requirement"
        ? "audit"
        : "timetable");
  const term = results.findLast((result) => result.tool === "solve_term");
  const degree = results.findLast((result) => result.tool === "plan_degree");
  const audit = results.findLast((result) => result.tool === "audit_progress");
  const item = results.findLast((result) => result.tool === "explain_requirement");
  return (
    <section className="surface plan-panel" aria-labelledby="plan-heading">
      <header className="panel-heading">
        <span className="section-icon" aria-hidden="true">
          ▦
        </span>
        <h2 id="plan-heading">{t("plan")}</h2>
      </header>
      <fieldset className="plan-tabs">
        <legend className="sr-only">{t("plan")}</legend>
        {tabNames.map((key) => (
          <button key={key} type="button" aria-pressed={tab === key} onClick={() => select(key)}>
            {t(key)}
          </button>
        ))}
      </fieldset>
      <div className="constraints">
        <h3>{t("constraints")}</h3>
        <ConstraintList value={constraints} remove={remove} disabled={readOnly} />
      </div>
      {tab === "timetable" && term && term.tool === "solve_term" ? (
        <TimetableView key={term.resultId ?? results.length} result={term.data} />
      ) : tab === "terms" && degree && degree.tool === "plan_degree" ? (
        <TermsView plan={degree.data} />
      ) : tab === "audit" && (audit || degree || item) ? (
        <AuditView
          audit={
            audit?.tool === "audit_progress"
              ? audit.data
              : degree?.tool === "plan_degree"
                ? degree.data.audit
                : undefined
          }
          item={item?.tool === "explain_requirement" ? item.data : undefined}
        />
      ) : (
        <EmptyPlan tab={tab} />
      )}
    </section>
  );
}
