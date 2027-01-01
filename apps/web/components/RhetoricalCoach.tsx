"use client";
import { useEffect, useId, useState, type RefObject } from "react";
import { useLocale, useTranslations } from "next-intl";
import type { Mode, SentenceScore, SignalId } from "@vibechecker/contracts";
import type { Verdict } from "../lib/check-stream";
import type { CoachFocus, CoachResponse } from "../lib/server/llm";
import { Icon } from "./Icons";

type SelectedSentence = { index: number; sentence: string; signals: SignalId[] };

function defaultPassage(text: string, sentences?: SentenceScore[]): string {
  if (sentences?.length) {
    const top = [...sentences]
      .sort((a, b) => b.score - a.score)
      .slice(0, 3)
      .sort((a, b) => a.start - b.start)
      .map((s) => text.slice(s.start, s.end).trim())
      .filter(Boolean);
    if (top.length) return top.join(" ").slice(0, 1800);
  }
  const normalized = text.trim();
  if (normalized.length <= 1400) return normalized;
  const cut = normalized.slice(0, 1400);
  const boundary = Math.max(cut.lastIndexOf(". "), cut.lastIndexOf("! "), cut.lastIndexOf("? "));
  return (boundary > 300 ? cut.slice(0, boundary + 1) : cut).trim();
}

export function RhetoricalCoach({
  essayText,
  mode,
  band,
  sentences,
  signals,
  selectedSentence,
  enabled,
  onApplyRewrite,
  sectionRef,
}: {
  essayText: string;
  mode: Mode;
  band: Verdict["band"];
  sentences?: Verdict["sentences"];
  signals: Verdict["signals"];
  selectedSentence?: SelectedSentence | null;
  enabled: boolean;
  onApplyRewrite: (original: string, replacement: string) => void;
  sectionRef?: RefObject<HTMLElement | null>;
}) {
  const t = useTranslations("coach");
  const locale = useLocale() as "en" | "zh-HK";
  const id = useId();
  const [scope, setScope] = useState<"sentence" | "passage">(selectedSentence ? "sentence" : "passage");
  const [excerpt, setExcerpt] = useState(() =>
    selectedSentence ? selectedSentence.sentence : defaultPassage(essayText, sentences),
  );
  const [fromSentence, setFromSentence] = useState<number | null>(selectedSentence?.index ?? null);
  const [focus, setFocus] = useState<CoachFocus>("clarity");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<"disabled" | "unconfigured" | "quota" | "unavailable" | "tooShort" | null>(null);
  const [coachData, setCoachData] = useState<CoachResponse | null>(null);
  const [copiedIdx, setCopiedIdx] = useState<number | null>(null);
  const [appliedIdx, setAppliedIdx] = useState<number | null>(null);

  useEffect(() => {
    if (!selectedSentence) return;
    setScope("sentence");
    setExcerpt(selectedSentence.sentence);
    setFromSentence(selectedSentence.index);
    setCoachData(null);
    setError(null);
    setAppliedIdx(null);
  }, [selectedSentence]);

  function switchScope(next: "sentence" | "passage") {
    setScope(next);
    setError(null);
    setAppliedIdx(null);
    if (next === "passage") {
      setFromSentence(null);
      setExcerpt(defaultPassage(essayText, sentences));
    } else if (selectedSentence) {
      setFromSentence(selectedSentence.index);
      setExcerpt(selectedSentence.sentence);
    } else if (sentences?.length) {
      const hottest = sentences.reduce((best, cur) => (cur.score > best.score ? cur : best), sentences[0]);
      setFromSentence(sentences.indexOf(hottest) + 1);
      setExcerpt(essayText.slice(hottest.start, hottest.end));
    }
  }

  async function runCoach() {
    if (!enabled) {
      setError("disabled");
      return;
    }
    const trimmed = excerpt.trim();
    if (trimmed.length < 12) {
      setError("tooShort");
      return;
    }
    setLoading(true);
    setError(null);
    setAppliedIdx(null);
    try {
      const activeSignals =
        scope === "sentence" && selectedSentence?.signals.length
          ? selectedSentence.signals
          : signals.map((s) => s.id);
      const res = await fetch("/api/coach", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({
          mode: scope,
          excerpt: trimmed,
          signals: activeSignals,
          band,
          focus,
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
      const data = (await res.json()) as CoachResponse;
      setCoachData(data);
    } catch {
      setError("unavailable");
    } finally {
      setLoading(false);
    }
  }

  async function copyRewrite(text: string, idx: number) {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedIdx(idx);
      window.setTimeout(() => setCopiedIdx((cur) => (cur === idx ? null : cur)), 1800);
    } catch {
      /* ignore clipboard denial */
    }
  }

  return <section ref={sectionRef} className="section coach-section" aria-labelledby={id + "-title"}>
    <div className="section-head">
      <div><h2 id={id + "-title"}>{t("title")}</h2></div>
      <p>{t("intro")}</p>
    </div>

    <div className="coach-panel plate">
      <div className="coach-top">
        <p className="coach-privacy"><Icon name="lock" /><span>{t("privacyNote")}</span></p>
        {fromSentence !== null && <span className="coach-source">{t("fromHeatmap", { n: fromSentence })}</span>}
      </div>

      <div className="coach-controls">
        <div className="coach-scope" role="group" aria-label={t("scopeLabel")}>
          <button type="button" className="pill" aria-pressed={scope === "passage"} onClick={() => switchScope("passage")}>
            {t("scopePassage")}
          </button>
          {(selectedSentence || (mode === "deep" && sentences?.length)) && (
            <button type="button" className="pill" aria-pressed={scope === "sentence"} onClick={() => switchScope("sentence")}>
              {t("scopeSentence")}
            </button>
          )}
        </div>

        <fieldset className="coach-focus">
          <legend>{t("focusLabel")}</legend>
          {(["clarity", "cadence", "voice", "specificity"] as const).map((item) => (
            <label key={item} className="focus-pill">
              <input
                type="radio"
                name={`coach-focus-${id}`}
                value={item}
                checked={focus === item}
                onChange={() => setFocus(item)}
                disabled={loading}
              />
              <span>{t(`focus.${item}`)}</span>
            </label>
          ))}
        </fieldset>
      </div>

      <div className="coach-editor">
        <label htmlFor={id + "-excerpt"}>{t("excerptLabel")}</label>
        <textarea
          id={id + "-excerpt"}
          value={excerpt}
          disabled={loading}
          maxLength={4000}
          placeholder={t("excerptPlaceholder")}
          onChange={(e) => {
            setExcerpt(e.target.value);
            setError(null);
          }}
          dir="auto"
        />
      </div>

      <div className="coach-actions">
        <button type="button" className="btn btn-primary" disabled={loading || !enabled} onClick={() => void runCoach()}>
          <Icon name="sliders" />{t(loading ? "runningButton" : "runButton")}
        </button>
        {!enabled && <p className="status" role="status">{t("disabled")}</p>}
      </div>

      {error && <p className="notice" role="alert">{t(error)}</p>}

      {coachData && <div className="coach-results" aria-live="polite">
        <div className="coach-summary-row">
          <p className="coach-summary">{coachData.summary}</p>
          <span className="coach-model">{t("modelTag", { model: coachData.model })}</span>
        </div>

        {coachData.issues.length > 0 && <div className="coach-block">
          <h3>{t("issuesHeading")}</h3>
          <ul className="coach-issues">
            {coachData.issues.map((issue, idx) => <li key={idx} className="coach-issue">
              <div className="coach-issue-head">
                <span className="coach-cat">{t(`category.${issue.category}`)}</span>
                <strong>{issue.label}</strong>
              </div>
              <p className="coach-quote" lang="en">“{issue.quote}”</p>
              <p className="coach-why">{issue.why}</p>
              <p className="coach-suggestion">{issue.suggestion}</p>
            </li>)}
          </ul>
        </div>}

        <div className="coach-block">
          <h3>{t("rewritesHeading")}</h3>
          <div className="coach-rewrites">
            {coachData.rewrites.map((rw, idx) => <article key={idx} className="coach-rewrite">
              <div className="coach-rewrite-head">
                <strong>{rw.angle}</strong>
              </div>
              <p className="coach-rewrite-text" lang="en">{rw.text}</p>
              <p className="coach-rewrite-why">{rw.rationale}</p>
              <div className="coach-rewrite-actions">
                <button type="button" className="btn btn-quiet" onClick={() => void copyRewrite(rw.text, idx)}>
                  <Icon name={copiedIdx === idx ? "check" : "book"} />{t(copiedIdx === idx ? "copied" : "copy")}
                </button>
                <button
                  type="button"
                  className="btn"
                  onClick={() => {
                    onApplyRewrite(excerpt.trim(), rw.text);
                    setAppliedIdx(idx);
                  }}
                >
                  <Icon name="pen" />{t("applyToDraft")}
                </button>
              </div>
              {appliedIdx === idx && <p className="coach-applied" role="status">{t("appliedNote")}</p>}
            </article>)}
          </div>
        </div>

        <div className="coach-prompt">
          <h3>{t("authorPromptHeading")}</h3>
          <p>{coachData.authorPrompt}</p>
        </div>
      </div>}
    </div>
  </section>;
}
