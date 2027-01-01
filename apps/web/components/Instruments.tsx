"use client";
import type { CSSProperties } from "react";
import { useLocale, useTranslations } from "next-intl";
import type { SignalId } from "@vibechecker/contracts";
import type { Verdict } from "../lib/check-stream";

type AiDirection = "lower" | "higher" | "neutral";

const SIGNAL_DIRECTION: Record<SignalId, AiDirection> = {
  e1: "lower",
  e2: "lower",
  e3: "higher",
  e4: "lower",
  e5: "higher",
  e6: "higher",
  e7: "higher",
  stylometry: "neutral",
};

function describeSignal(id: SignalId, value: number, humanReference: number) {
  const dir = SIGNAL_DIRECTION[id];
  const scale = Math.max(Math.abs(humanReference), id === "e6" || id === "e7" || id === "stylometry" ? 0.25 : 1);
  const rawRel = (value - humanReference) / scale;
  const directionalShift = dir === "lower" ? -rawRel : rawRel;
  const trackRatio = dir === "neutral" ? rawRel : directionalShift;
  const clampedPct = 50 + Math.max(-44, Math.min(44, trackRatio * 50));

  if (dir === "neutral") {
    return { tone: "neutral" as const, verdictKey: "contextDependent" as const, pct: clampedPct, axisMode: "neutral" as const };
  }
  const threshold = Math.abs(humanReference) <= 1 ? 0.14 : 0.12;
  if (directionalShift >= threshold) {
    return { tone: "ai" as const, verdictKey: "aiLeaning" as const, pct: clampedPct, axisMode: "directional" as const };
  }
  if (directionalShift <= -threshold) {
    return { tone: "human" as const, verdictKey: "humanLeaning" as const, pct: clampedPct, axisMode: "directional" as const };
  }
  return { tone: "neutral" as const, verdictKey: "nearMedian" as const, pct: clampedPct, axisMode: "directional" as const };
}

function Sparkline({ samples, label }: { samples: number[]; label: string }) {
  const min = Math.min(...samples);
  const max = Math.max(...samples);
  return <svg viewBox="0 0 140 32" className="sparkline" role="img" aria-label={label} preserveAspectRatio="none">
    <polyline points={samples.map((v, i) => `${2 + (i / Math.max(1, samples.length - 1)) * 136},${max === min ? 16 : 29 - ((v - min) / (max - min)) * 26}`).join(" ")}
      fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" vectorEffect="non-scaling-stroke" />
  </svg>;
}

export function Signals({ result }: { result: Verdict }) {
  const t = useTranslations("result");
  const locale = useLocale();
  return <section className="section" aria-labelledby="signals-title">
    <div className="section-head">
      <div><h2 id="signals-title">{t("signals")}</h2></div>
      <p>{t("signalsIntro")}</p>
    </div>
    <div className="notes-row plates">{result.signals.map(({ id, value, humanReference, samples }) => {
      const format = new Intl.NumberFormat(locale, { style: id === "e6" || id === "stylometry" ? "percent" : "decimal", maximumFractionDigits: 2 });
      const info = describeSignal(id, value, humanReference);
      const you = { "--you": `${info.pct}%` } as CSSProperties;
      return <article className="note" key={id}>
        <div className="note-head">
          <h3>{t(`${id}.title`)}</h3>
          <span className="sig-verdict" data-tone={info.tone}>{t(`sigVerdict.${info.verdictKey}`)}</span>
        </div>
        <p>{t(`${id}.detail`)}</p>
        {samples && samples.length > 1 && <Sparkline samples={samples} label={t("series")} />}
        <div className="cmp-block">
          <div className="cmp" style={you} aria-hidden="true"><i className="ref" /><i className="you" /></div>
          <div className="cmp-axis" aria-hidden="true">
            <span>{t(info.axisMode === "neutral" ? "sigAxis.lower" : "sigAxis.human")}</span>
            <span>{t(info.axisMode === "neutral" ? "sigAxis.higher" : "sigAxis.ai")}</span>
          </div>
        </div>
        <dl>
          <div><dt>{t("you")}</dt><dd>{format.format(value)}</dd></div>
          <div><dt>{t("ref")}</dt><dd>{format.format(humanReference)}</dd></div>
        </dl>
      </article>;
    })}</div>
  </section>;
}
