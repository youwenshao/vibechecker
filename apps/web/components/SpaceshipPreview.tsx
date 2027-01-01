"use client";
import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import { useRouter } from "next/navigation";
import { useLocale, useTranslations } from "next-intl";
import { wordCount } from "../lib/essay";
import type { SpaceshipResponseData } from "../lib/server/llm";
import { DemandCard } from "./DemandCard";
import { Icon } from "./Icons";

function splitSentences(text: string): string[] {
  const matches = text.match(/[^.!?]+(?:[.!?]+|$)/g);
  if (!matches) return [];
  return matches
    .map((s) => s.trim())
    .filter((s) => s.length >= 4)
    .slice(0, 20);
}

const PRESETS = {
  seminar: { register: 64, evidence: 55, conciseness: 48, stance: 62 },
  journal: { register: 86, evidence: 84, conciseness: 78, stance: 76 },
  counter: { register: 74, evidence: 72, conciseness: 60, stance: 88 },
} as const;

export function SpaceshipPreview() {
  const t = useTranslations("spaceship");
  const locale = useLocale() as "en" | "zh-HK";
  const router = useRouter();
  const id = useId();
  const box = useRef<HTMLTextAreaElement>(null);

  const [draft, setDraft] = useState(() => t("sampleDraft"));
  const [history, setHistory] = useState<string[]>([]);
  const [lockedPhrases, setLockedPhrases] = useState<string[]>(() => [t("lockedPhrase")]);
  const [lockInput, setLockInput] = useState("");
  const [weights, setWeights] = useState<Record<number, number>>({ 0: 7, 1: 5 });

  const [register, setRegister] = useState(72);
  const [evidence, setEvidence] = useState(64);
  const [conciseness, setConciseness] = useState(55);
  const [stance, setStance] = useState(78);
  const [directionNote, setDirectionNote] = useState("");

  const [enabled, setEnabled] = useState(true);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<"disabled" | "unconfigured" | "quota" | "unavailable" | "tooShort" | null>(null);
  const [result, setResult] = useState<SpaceshipResponseData | null>(null);
  const [activeIdx, setActiveIdx] = useState(0);

  useEffect(() => {
    let mounted = true;
    fetch("/api/quota", { cache: "no-store" })
      .then((r) => (r.ok ? r.json() : null))
      .then((q) => {
        if (mounted && q?.flags && q.flags.spaceship_enabled === false) {
          setEnabled(false);
        }
      })
      .catch(() => {});
    return () => {
      mounted = false;
    };
  }, []);

  const sentences = splitSentences(draft);
  const words = wordCount(draft);

  function setSentenceWeight(index: number, delta: number) {
    setWeights((prev) => {
      const current = prev[index] ?? 5;
      const next = Math.max(0, Math.min(10, current + delta));
      return { ...prev, [index]: next };
    });
  }

  function addLockPhrase(raw: string) {
    const clean = raw.trim().slice(0, 80);
    if (!clean || lockedPhrases.length >= 6) return;
    if (lockedPhrases.some((p) => p.toLowerCase() === clean.toLowerCase())) return;
    setLockedPhrases((prev) => [...prev, clean]);
    setLockInput("");
  }

  function onLockSubmit(e: FormEvent) {
    e.preventDefault();
    addLockPhrase(lockInput);
  }

  function lockSelection() {
    const el = box.current;
    if (!el) return;
    const picked = draft.slice(el.selectionStart, el.selectionEnd).trim();
    if (picked.length >= 2) addLockPhrase(picked);
  }

  function applyPreset(key: keyof typeof PRESETS) {
    const p = PRESETS[key];
    setRegister(p.register);
    setEvidence(p.evidence);
    setConciseness(p.conciseness);
    setStance(p.stance);
  }

  async function generateBranches() {
    if (!enabled) {
      setError("disabled");
      return;
    }
    const trimmed = draft.trim();
    if (trimmed.length < 20) {
      setError("tooShort");
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const sentenceWeights = sentences.map((text, idx) => ({
        index: idx + 1,
        text: text.slice(0, 600),
        weight: weights[idx] ?? 5,
      }));
      const res = await fetch("/api/spaceship", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({
          draft: trimmed,
          lockedPhrases,
          sentenceWeights,
          axes: { register, evidence, conciseness, stance },
          directionNote: directionNote.trim() || undefined,
          locale,
        }),
      });
      if (!res.ok) {
        const body = await res.json().catch(() => ({}));
        const code = body?.code;
        if (code === "disabled" || code === "unconfigured" || code === "quota") {
          setError(code);
        } else {
          setError("unavailable");
        }
        return;
      }
      const data = (await res.json()) as SpaceshipResponseData;
      setResult(data);
      setActiveIdx(0);
    } catch {
      setError("unavailable");
    } finally {
      setLoading(false);
    }
  }

  function acceptActiveBranch() {
    const branch = result?.branches[activeIdx];
    if (!branch) return;
    setHistory((prev) => [...prev, draft]);
    const base = draft.trimEnd();
    const joiner = /[.!?]$/.test(base) || base.length === 0 ? " " : " ";
    setDraft(`${base}${joiner}${branch.text.trim()}`);
    setResult(null);
    setActiveIdx(0);
    requestAnimationFrame(() => box.current?.focus());
  }

  function undoAccept() {
    if (!history.length) return;
    const prevDraft = history[history.length - 1];
    setHistory((prev) => prev.slice(0, -1));
    setDraft(prevDraft);
    requestAnimationFrame(() => box.current?.focus());
  }

  function sendToCheck() {
    if (!draft.trim()) return;
    try {
      window.sessionStorage.setItem("vc_handoff_draft", draft);
    } catch {
      /* ignore storage failure */
    }
    router.push(`/${locale}`);
  }

  const activeBranch = result?.branches[activeIdx];

  return (
    <div>
      <header className="studio-hero">
        <div>
          <span className="studio-badge">{t("badge")}</span>
          <h1>{t("title")}</h1>
          <p>{t("intro")}</p>
        </div>
      </header>

      <div className="ship-grid">
        <aside className="focus-rail" aria-label={t("focusTitle")}>
          <h2>{t("focusTitle")}</h2>
          <p className="focus-help">{t("focusHelp")}</p>
          {sentences.length ? (
            sentences.map((sentence, idx) => {
              const weight = weights[idx] ?? 5;
              return (
                <div className="focus-row" key={`${idx}-${sentence.slice(0, 12)}`}>
                  <span className="focus-id" title={sentence}>
                    S{idx + 1}
                  </span>
                  <div className="focus-controls" role="group" aria-label={t("focusWeightLabel", { n: idx + 1 })}>
                    <button
                      type="button"
                      className="focus-step"
                      aria-label={t("focusDecrease", { n: idx + 1 })}
                      disabled={weight <= 0}
                      onClick={() => setSentenceWeight(idx, -1)}
                    >
                      -
                    </button>
                    <span className="focus-segs" aria-hidden="true">
                      {Array.from({ length: 10 }, (_, segIdx) => (
                        <i key={segIdx} className={segIdx < weight ? "on" : undefined} />
                      ))}
                    </span>
                    <button
                      type="button"
                      className="focus-step"
                      aria-label={t("focusIncrease", { n: idx + 1 })}
                      disabled={weight >= 10}
                      onClick={() => setSentenceWeight(idx, 1)}
                    >
                      +
                    </button>
                    <span className="focus-val">{weight}</span>
                  </div>
                </div>
              );
            })
          ) : (
            <p className="focus-help">{t("focusEmpty")}</p>
          )}
        </aside>

        <section className="draft-canvas" aria-label={t("canvasTitle")}>
          <div className="lock-bar">
            <div className="lock-head">
              <span className="lock-label">{t("lockedLabel")}</span>
              <button type="button" className="btn btn-quiet lock-sel-btn" onClick={lockSelection}>
                <Icon name="pen" />
                {t("lockSelection")}
              </button>
            </div>
            <div className="lock-chips">
              {lockedPhrases.length ? (
                lockedPhrases.map((phrase) => (
                  <span className="lock-chip" key={phrase}>
                    <mark className="phrase-lock">{phrase}</mark>
                    <button
                      type="button"
                      className="lock-remove"
                      aria-label={t("removeLock", { phrase })}
                      onClick={() => setLockedPhrases((prev) => prev.filter((p) => p !== phrase))}
                    >
                      ×
                    </button>
                  </span>
                ))
              ) : (
                <span className="focus-help">{t("noLocks")}</span>
              )}
            </div>
            <form className="lock-form" onSubmit={onLockSubmit}>
              <label htmlFor={id + "-lock"} className="sr-only">
                {t("lockInputLabel")}
              </label>
              <input
                id={id + "-lock"}
                type="text"
                maxLength={80}
                value={lockInput}
                placeholder={t("lockPlaceholder")}
                onChange={(e) => setLockInput(e.target.value)}
              />
              <button type="submit" className="btn" disabled={!lockInput.trim() || lockedPhrases.length >= 6}>
                {t("lockAdd")}
              </button>
            </form>
          </div>

          <div className="ship-editor">
            <label htmlFor="spaceship-draft">{t("draftLabel")}</label>
            <textarea
              ref={box}
              id="spaceship-draft"
              className="ship-textarea"
              value={draft}
              disabled={loading}
              placeholder={t("draftPlaceholder")}
              onChange={(e) => {
                setDraft(e.target.value);
                setError(null);
              }}
              dir="auto"
            />
            <div className="canvas-foot">
              <span className="ship-count">{t("wordCount", { n: words })}</span>
              <div className="canvas-foot-actions">
                {history.length > 0 && (
                  <button type="button" className="btn btn-quiet" onClick={undoAccept}>
                    {t("undoAccept")}
                  </button>
                )}
                <button
                  type="button"
                  className="btn btn-quiet"
                  onClick={() => {
                    setDraft(t("sampleDraft"));
                    setHistory([]);
                    setResult(null);
                    setError(null);
                  }}
                >
                  {t("resetSample")}
                </button>
                <button type="button" className="btn" disabled={!draft.trim()} onClick={sendToCheck}>
                  {t("sendToCheck")}
                  <Icon name="arrow" />
                </button>
              </div>
            </div>
          </div>

          <div className="branch-box" aria-live="polite">
            {result && activeBranch ? (
              <>
                <div className="branch-head">
                  <h2>{t("branchesHeading")}</h2>
                  <span className="coach-model">{t("modelTag", { model: result.model })}</span>
                </div>
                <p className="branch-summary">{result.steeringSummary}</p>
                <div className="branch-tabs" role="group" aria-label={t("branchesHeading")}>
                  {result.branches.map((branch, idx) => (
                    <button
                      type="button"
                      key={branch.id}
                      className="pill"
                      aria-pressed={activeIdx === idx}
                      onClick={() => setActiveIdx(idx)}
                    >
                      {t("branchTab", { n: idx + 1, title: branch.title })}
                    </button>
                  ))}
                </div>
                <p className="draft-prose speculative-tail" lang="en">
                  {activeBranch.text}
                </p>
                <p className="branch-move">{activeBranch.move}</p>
                {activeBranch.lockedUsed.length > 0 && (
                  <p className="branch-anchors">
                    {t("lockedAnchored", { list: activeBranch.lockedUsed.join(", ") })}
                  </p>
                )}
                <div className="branch-actions">
                  <button type="button" className="btn btn-primary" onClick={acceptActiveBranch}>
                    <Icon name="check" />
                    {t("acceptBranch")}
                  </button>
                </div>
              </>
            ) : (
              <p className="draft-prose speculative-tail">{t("sampleTail")}</p>
            )}
          </div>
        </section>

        <aside className="steer-deck" aria-label={t("deckTitle")}>
          <h2>{t("deckTitle")}</h2>

          <div className="preset-block">
            <span className="preset-label">{t("presetsLabel")}</span>
            <div className="preset-row">
              <button type="button" className="pill" onClick={() => applyPreset("seminar")}>
                {t("presetSeminar")}
              </button>
              <button type="button" className="pill" onClick={() => applyPreset("journal")}>
                {t("presetJournal")}
              </button>
              <button type="button" className="pill" onClick={() => applyPreset("counter")}>
                {t("presetCounter")}
              </button>
            </div>
          </div>

          {[
            { id: "reg", label: t("axisRegister"), val: register, set: setRegister },
            { id: "ev", label: t("axisEvidence"), val: evidence, set: setEvidence },
            { id: "con", label: t("axisConciseness"), val: conciseness, set: setConciseness },
            { id: "st", label: t("axisStance"), val: stance, set: setStance },
          ].map((axis) => (
            <label className="steer-axis" key={axis.id}>
              <span className="steer-axis-head">
                <span>{axis.label}</span>
                <span>{axis.val}</span>
              </span>
              <input
                type="range"
                min={0}
                max={100}
                value={axis.val}
                disabled={loading}
                onChange={(e) => axis.set(Number(e.target.value))}
              />
            </label>
          ))}

          <div className="steer-note-field">
            <label htmlFor={id + "-note"}>{t("directionLabel")}</label>
            <input
              id={id + "-note"}
              type="text"
              maxLength={240}
              value={directionNote}
              disabled={loading}
              placeholder={t("directionPlaceholder")}
              onChange={(e) => setDirectionNote(e.target.value)}
            />
          </div>

          <button
            type="button"
            className="btn btn-primary"
            disabled={loading || !enabled}
            onClick={() => void generateBranches()}
          >
            <Icon name="sliders" />
            {t(loading ? "generatingButton" : "generateButton")}
          </button>

          {!enabled && (
            <p className="status" role="status">
              {t("disabled")}
            </p>
          )}
          {error && (
            <p className="notice" role="alert">
              {t(error)}
            </p>
          )}
          <p className="coach-privacy">
            <Icon name="lock" />
            <span>{t("privacyNote")}</span>
          </p>
        </aside>
      </div>

      <DemandCard
        featureKey="spaceship_studio"
        title={t("demandTitle")}
        body={t("demandBody")}
      />
    </div>
  );
}
