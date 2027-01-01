"use client";
import { useId, useMemo, useRef, useState, type FormEvent } from "react";
import { useTranslations } from "next-intl";
import { PILOT_CATALOG, type CatalogCourse, type Weekday } from "../lib/cusis/catalog";
import { parseCatalogSnapshot } from "../lib/cusis/ingest";
import {
  auditDegree,
  buildTimetableIcs,
  checkPrerequisites,
  parsePromptConstraints,
  planTwoTermSequence,
  solveTimetables,
  type HardConstraints,
} from "../lib/cusis/solver";
import { DemandCard } from "./DemandCard";
import { Icon } from "./Icons";

const COMPLETED_OPTIONS = ["ENGG1110", "ENGG2440", "CSCI1130", "CSCI2100"] as const;
const DEFAULT_TARGETS = ["CSCI3100", "CSCI3150", "CSCI3160", "STAT2001", "UGFH1000", "UGFN1000"] as const;
const DAYS: Weekday[] = ["MON", "TUE", "WED", "THU", "FRI"];
const SLOTS = [
  { label: "08:30", min: 510 },
  { label: "10:30", min: 630 },
  { label: "12:30", min: 750 },
  { label: "14:30", min: 870 },
  { label: "16:30", min: 990 },
] as const;

function downloadIcs(filename: string, contents: string) {
  const blob = new Blob([contents], { type: "text/calendar;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}

export function AutoCusisPreview() {
  const t = useTranslations("autocusis");
  const id = useId();
  const catalogInputRef = useRef<HTMLInputElement>(null);

  const [catalog, setCatalog] = useState<CatalogCourse[]>(PILOT_CATALOG);
  const [customMeta, setCustomMeta] = useState<{
    count: number;
    pct: number;
    unparsed: Record<string, string[]>;
  } | null>(null);
  const [importError, setImportError] = useState(false);

  const [prompt, setPrompt] = useState(() => t("userPrompt"));
  const [completed, setCompleted] = useState<string[]>(["ENGG1110", "ENGG2440", "CSCI1130", "CSCI2100"]);
  const [targets, setTargets] = useState<string[]>(["CSCI3100", "STAT2001", "UGFH1000"]);
  const [constraints, setConstraints] = useState<HardConstraints>({
    blockFridayMorning: true,
    noEarlyMorning: false,
    blockWednesdayAfternoon: false,
    maxUnits: 18,
  });
  const [unknownCodes, setUnknownCodes] = useState<string[]>([]);
  const [optionIdx, setOptionIdx] = useState(0);
  const [planView, setPlanView] = useState<"single" | "two_term">("single");

  const completedSet = useMemo(() => new Set(completed), [completed]);
  const targetOptions = useMemo(() => {
    const customCodes = catalog.map((c) => c.code).filter((c) => !COMPLETED_OPTIONS.includes(c as typeof COMPLETED_OPTIONS[number]));
    return customMeta ? customCodes : [...DEFAULT_TARGETS];
  }, [catalog, customMeta]);

  const solved = useMemo(
    () => solveTimetables(targets, completed, constraints, 3, catalog),
    [targets, completed, constraints, catalog],
  );
  const twoTerm = useMemo(
    () => planTwoTermSequence(targets, completed, constraints, catalog),
    [targets, completed, constraints, catalog],
  );

  const safeOptionIdx = Math.min(optionIdx, Math.max(0, solved.solutions.length - 1));
  const activeSolution = solved.solutions[safeOptionIdx] ?? null;

  const audit = useMemo(
    () => auditDegree(completed, activeSolution ? activeSolution.items.map((i) => i.code) : [], catalog),
    [completed, activeSolution, catalog],
  );

  function toggleItem(list: string[], code: string, setter: (next: string[]) => void) {
    setter(list.includes(code) ? list.filter((c) => c !== code) : [...list, code]);
    setOptionIdx(0);
  }

  function applyPreset(kind: "standard" | "noFri" | "missingPrereq") {
    setUnknownCodes([]);
    setOptionIdx(0);
    if (kind === "standard") {
      setCompleted(["ENGG1110", "ENGG2440", "CSCI1130", "CSCI2100"]);
      setTargets(["CSCI3100", "STAT2001", "UGFH1000"]);
      setConstraints({ blockFridayMorning: false, noEarlyMorning: false, blockWednesdayAfternoon: false, maxUnits: 18 });
      setPrompt("Schedule CSCI3100, STAT2001, and UGFH1000 for Term 2.");
    } else if (kind === "noFri") {
      setCompleted(["ENGG1110", "ENGG2440", "CSCI1130", "CSCI2100"]);
      setTargets(["CSCI3100", "CSCI3150", "STAT2001"]);
      setConstraints({ blockFridayMorning: true, noEarlyMorning: true, blockWednesdayAfternoon: false, maxUnits: 18 });
      setPrompt("Keep Friday mornings free and avoid 8:30 classes for CSCI3100, CSCI3150, and STAT2001.");
    } else {
      setCompleted(["ENGG1110", "ENGG2440"]);
      setTargets(["CSCI3100", "CSCI3160", "STAT2001"]);
      setConstraints({ blockFridayMorning: true, noEarlyMorning: false, blockWednesdayAfternoon: false, maxUnits: 18 });
      setPrompt("Check CSCI3100 and CSCI3160 eligibility without CSCI2100.");
    }
  }

  function solveFromPrompt(e: FormEvent) {
    e.preventDefault();
    const parsed = parsePromptConstraints(prompt, { targets, completed, constraints }, catalog);
    setTargets(parsed.targets);
    setConstraints(parsed.constraints);
    setUnknownCodes(parsed.unknownCodes);
    setOptionIdx(0);
  }

  async function importCatalogJson(file?: File) {
    if (!file) return;
    setImportError(false);
    try {
      const json = JSON.parse(await file.text());
      const parsed = parseCatalogSnapshot(json);
      setCatalog(parsed.courses);
      setCustomMeta({
        count: parsed.courses.length,
        pct: parsed.coverage.pct,
        unparsed: parsed.unparsedNotes,
      });
      const firstTargets = parsed.courses
        .map((c) => c.code)
        .filter((c) => !completedSet.has(c))
        .slice(0, 3);
      if (firstTargets.length) setTargets(firstTargets);
      setOptionIdx(0);
    } catch {
      setImportError(true);
    } finally {
      if (catalogInputRef.current) catalogInputRef.current.value = "";
    }
  }

  const groupLabels: Record<string, string> = {
    foundation: t("groupFoundation"),
    major_core: t("groupMajorCore"),
    major_elective: t("groupMajorElective"),
    university_core: t("groupUniCore"),
  };

  function cellContent(day: Weekday, min: number) {
    const blocked =
      (constraints.blockFridayMorning && day === "FRI" && min < 750) ||
      (constraints.noEarlyMorning && min < 600) ||
      (constraints.blockWednesdayAfternoon && day === "WED" && min >= 780);
    if (!activeSolution) return { label: blocked ? t("blockedSlot") : "", slot: false, blocked };
    const hit = activeSolution.items.find((item) =>
      item.section.meetings.some((m) => m.day === day && m.startMin <= min && m.endMin > min),
    );
    if (hit) {
      const mtg = hit.section.meetings.find((m) => m.day === day && m.startMin <= min && m.endMin > min);
      return { label: `${hit.code}-${hit.section.section}${mtg ? ` · ${mtg.room}` : ""}`, slot: true, blocked: false };
    }
    return { label: blocked ? t("blockedSlot") : "", slot: false, blocked };
  }

  return (
    <div>
      <header className="studio-hero">
        <div>
          <span className="studio-badge">{t("badge")}</span>
          <h1>{t("title")}</h1>
          <p>{t("intro")}</p>
        </div>
        <div className="cusis-catalog-tools">
          <input
            ref={catalogInputRef}
            type="file"
            accept=".json,application/json"
            className="file-input"
            tabIndex={-1}
            aria-label={t("importCatalogHelp")}
            onChange={(e) => void importCatalogJson(e.target.files?.[0])}
          />
          <button
            type="button"
            className="btn btn-quiet"
            onClick={() => catalogInputRef.current?.click()}
          >
            <Icon name="attach" />
            {t("importCatalog")}
          </button>
          {customMeta && (
            <button
              type="button"
              className="btn btn-quiet"
              onClick={() => {
                setCatalog(PILOT_CATALOG);
                setCustomMeta(null);
                setImportError(false);
                setTargets(["CSCI3100", "STAT2001", "UGFH1000"]);
              }}
            >
              {t("resetCatalog")}
            </button>
          )}
        </div>
      </header>

      <p className="pilot-note">{t("pilotNotice")}</p>
      {importError && <p className="notice" role="alert">{t("importError")}</p>}
      {customMeta && (
        <div className="pilot-note" role="status">
          <p>{t("importSuccess", { count: customMeta.count, pct: customMeta.pct })}</p>
          {Object.entries(customMeta.unparsed).map(([code, notes]) => (
            <p className="cusis-warn" key={code}>
              {t("manualCheckNote", { code, note: notes.join("; ") })}
            </p>
          ))}
        </div>
      )}

      <div className="cusis-split">
        <aside className="chat-pane" aria-label={t("chatTitle")}>
          <h2>{t("chatTitle")}</h2>

          <div className="preset-row">
            <button type="button" className="pill" onClick={() => applyPreset("standard")}>
              {t("presetStandard")}
            </button>
            <button type="button" className="pill" onClick={() => applyPreset("noFri")}>
              {t("presetNoFri")}
            </button>
            <button type="button" className="pill" onClick={() => applyPreset("missingPrereq")}>
              {t("presetPrereq")}
            </button>
          </div>

          <form className="cusis-form" onSubmit={solveFromPrompt}>
            <label htmlFor={id + "-prompt"}>{t("promptLabel")}</label>
            <textarea
              id={id + "-prompt"}
              value={prompt}
              placeholder={t("promptPlaceholder")}
              onChange={(e) => setPrompt(e.target.value)}
            />
            <button type="submit" className="btn btn-primary">
              <Icon name="sliders" />
              {t("solveButton")}
            </button>
          </form>

          <div className="cusis-chip-group">
            <span className="cusis-group-label">{t("completedTitle")}</span>
            <div className="chip-wrap">
              {COMPLETED_OPTIONS.map((code) => (
                <button
                  type="button"
                  key={code}
                  className="pill"
                  aria-pressed={completed.includes(code)}
                  onClick={() => toggleItem(completed, code, setCompleted)}
                >
                  {code}
                </button>
              ))}
            </div>
          </div>

          <div className="cusis-chip-group">
            <span className="cusis-group-label">{t("targetTitle")}</span>
            <div className="chip-wrap">
              {targetOptions.map((code) => (
                <button
                  type="button"
                  key={code}
                  className="pill"
                  aria-pressed={targets.includes(code)}
                  onClick={() => toggleItem(targets, code, setTargets)}
                >
                  {code}
                </button>
              ))}
            </div>
          </div>

          <div className="cusis-chip-group">
            <span className="cusis-group-label">{t("constraintsTitle")}</span>
            <div className="chip-wrap">
              <button
                type="button"
                className="pill"
                aria-pressed={constraints.blockFridayMorning}
                onClick={() => {
                  setConstraints((c) => ({ ...c, blockFridayMorning: !c.blockFridayMorning }));
                  setOptionIdx(0);
                }}
              >
                {t("constraintFriMorning")}
              </button>
              <button
                type="button"
                className="pill"
                aria-pressed={constraints.noEarlyMorning}
                onClick={() => {
                  setConstraints((c) => ({ ...c, noEarlyMorning: !c.noEarlyMorning }));
                  setOptionIdx(0);
                }}
              >
                {t("constraintNoEarly")}
              </button>
              <button
                type="button"
                className="pill"
                aria-pressed={constraints.blockWednesdayAfternoon}
                onClick={() => {
                  setConstraints((c) => ({ ...c, blockWednesdayAfternoon: !c.blockWednesdayAfternoon }));
                  setOptionIdx(0);
                }}
              >
                {t("constraintWedAfternoon")}
              </button>
            </div>
          </div>

          <div className="chat-msg" role="status" aria-live="polite">
            <p>
              {solved.solutions.length > 0
                ? t("summarySolved", {
                    evaluated: solved.evaluated,
                    count: solved.solutions.length,
                    units: solved.totalUnits,
                  })
                : t("summaryConflict", { evaluated: solved.evaluated })}
            </p>
            {solved.blockedByPrereq.map((gap) => (
              <p className="cusis-warn" key={gap.code}>
                {t("prereqBlocked", { code: gap.code, missing: gap.missing.join(", ") })}
              </p>
            ))}
            {solved.conflicts.map((msg, idx) => (
              <p className="cusis-warn" key={idx}>
                {msg}
              </p>
            ))}
            {unknownCodes.length > 0 && (
              <p className="cusis-warn">{t("unknownCodes", { codes: unknownCodes.join(", ") })}</p>
            )}
          </div>
        </aside>

        <section className="timetable-pane" aria-label={t("timetableTitle")}>
          <div className="tt-bar">
            <h2>{t("timetableTitle")}</h2>
            <div className="tt-actions">
              <div className="tt-options" role="group" aria-label={t("timetableTitle")}>
                <button
                  type="button"
                  className="pill"
                  aria-pressed={planView === "single"}
                  onClick={() => setPlanView("single")}
                >
                  {t("viewSingleTerm")}
                </button>
                <button
                  type="button"
                  className="pill"
                  aria-pressed={planView === "two_term"}
                  onClick={() => setPlanView("two_term")}
                >
                  {t("viewTwoTerm")}
                </button>
              </div>
              {planView === "single" && solved.solutions.length > 0 && (
                <>
                  <div className="tt-options" role="group" aria-label={t("optionTab", { n: 1 })}>
                    {solved.solutions.map((sol, idx) => (
                      <button
                        type="button"
                        key={sol.id}
                        className="pill"
                        aria-pressed={safeOptionIdx === idx}
                        onClick={() => setOptionIdx(idx)}
                      >
                        {t("optionTab", { n: idx + 1 })}
                      </button>
                    ))}
                  </div>
                  {activeSolution && (
                    <button
                      type="button"
                      className="btn btn-quiet"
                      onClick={() => downloadIcs("autocusis-term2.ics", buildTimetableIcs(activeSolution))}
                    >
                      <Icon name="download" />
                      {t("exportIcs")}
                    </button>
                  )}
                </>
              )}
            </div>
          </div>

          {planView === "single" ? (
            <div className="tt-grid">
              <div className="tt-cell tt-head">{t("timeHeader")}</div>
              {DAYS.map((d) => (
                <div className="tt-cell tt-head" key={d}>
                  {d}
                </div>
              ))}
              {SLOTS.map((slot) => (
                <div className="tt-row-group" key={slot.label} style={{ display: "contents" }}>
                  <div className="tt-cell tt-time">{slot.label}</div>
                  {DAYS.map((day) => {
                    const cell = cellContent(day, slot.min);
                    return (
                      <div
                        key={`${day}-${slot.label}`}
                        className={`tt-cell${cell.slot ? " tt-slot" : cell.blocked ? " tt-blocked" : ""}`}
                      >
                        {cell.label}
                      </div>
                    );
                  })}
                </div>
              ))}
            </div>
          ) : (
            <div className="two-term-grid">
              <div className="term-card">
                <h3>{t("term1Heading")}</h3>
                {twoTerm.term1.solutions[0]?.items.length ? (
                  <ul className="term-list">
                    {twoTerm.term1.solutions[0].items.map((item) => (
                      <li key={item.code}>
                        <strong>
                          {item.code}-{item.section.section}
                        </strong>{" "}
                        <span>{item.title}</span>
                        {twoTerm.autoPrereqs.includes(item.code) && (
                          <span className="alpha-badge">{t("autoAddedPrereq")}</span>
                        )}
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="focus-help">{twoTerm.term1.conflicts.join(" ") || t("summaryConflict", { evaluated: 0 })}</p>
                )}
              </div>

              <div className="term-card">
                <h3>{t("term2Heading")}</h3>
                {twoTerm.term2.solutions[0]?.items.length ? (
                  <ul className="term-list">
                    {twoTerm.term2.solutions[0].items.map((item) => (
                      <li key={item.code}>
                        <strong>
                          {item.code}-{item.section.section}
                        </strong>{" "}
                        <span>{item.title}</span>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="focus-help">{twoTerm.term2.conflicts.join(" ") || t("auditSatisfied")}</p>
                )}
              </div>
            </div>
          )}

          <div>
            <h3>{t("auditTitle")}</h3>
            <ul className="audit-list">
              {audit.map((row) => (
                <li key={row.group}>
                  <strong>{groupLabels[row.group] ?? row.group}</strong>
                  <span>
                    {t("unitsProgress", {
                      done: row.completedUnits,
                      planned: row.plannedUnits,
                      target: row.targetUnits,
                    })}
                    {" · "}
                    {row.remainingUnits === 0
                      ? t("prereqOk")
                      : t("auditRemaining", { n: row.remainingUnits })}
                  </span>
                </li>
              ))}
              {targets
                .filter((code) => catalog.some((c) => c.code === code))
                .map((code) => {
                  const status = checkPrerequisites(code, completedSet, catalog);
                  return (
                    <li key={code}>
                      <strong>{code}</strong>
                      <span>
                        {status.ok
                          ? t("auditSatisfied")
                          : t("prereqBlocked", { code, missing: status.missing.join(", ") })}
                      </span>
                    </li>
                  );
                })}
            </ul>
          </div>
        </section>
      </div>

      <DemandCard
        featureKey="autocusis"
        title={t("demandTitle")}
        body={t("demandBody")}
      />
    </div>
  );
}
