"use client";
import type { ReactNode, RefObject } from "react";
import { useLocale, useTranslations } from "next-intl";
import type { Mode } from "@vibechecker/contracts";
import type { Stage, Verdict } from "../lib/check-stream";
import { passDate } from "../lib/brand";
import { CautionText } from "./CautionText";
import { Icon } from "./Icons";
import { Look, StampedMark, cx } from "./Marks";
import { StatusTicker } from "./StatusTicker";

export type Panel = "how" | "why" | "wrong";

export function StatusBox({ stage, done }: { stage?: Stage; done?: boolean }) {
  const t = useTranslations("home");
  return <div className="status-box">
    <span className="status-eyes"><Look happy={done} /></span>
    {done ? <p role="status">{t("done")}</p> : <StatusTicker stage={stage ?? "loading"} />}
  </div>;
}

export function HouseRule({ className }: { className?: string }) {
  const t = useTranslations("result");
  return <aside className={cx("house-rule", className)} aria-label={t("cautionLabel")}>
    <span className="dot"><StampedMark /></span>
    <p><CautionText /></p>
  </aside>;
}

export function CalibrationReadout({
  result,
  mode,
  at,
  testId,
}: {
  result: Pick<Verdict, "index" | "interval" | "band" | "wordCount">;
  mode: Mode;
  at?: number;
  testId?: string;
}) {
  const t = useTranslations();
  const locale = useLocale();
  const low = Math.max(0, Math.min(100, result.interval.low));
  const high = Math.max(low, Math.min(100, result.interval.high));
  const width = Math.max(2, high - low);

  return <div className="cal-card plate">
    <div className="cal-head">
      <div className="cal-score">
        <strong data-testid={testId}>{result.index}</strong>
        <span>/100</span>
      </div>
      <div className="cal-meta">
        <span className="cal-band" data-band={result.band}>{t(`result.bands.${result.band}`)}</span>
        <span className="cal-mode">{t(mode === "deep" ? "result.deepShort" : "home.quick")}{at ? ` · ${passDate(at, locale)}` : ""}</span>
      </div>
    </div>

    <div className="cal-scale">
      <div className="cal-track" aria-hidden="true">
        <span className="cal-zone cal-zone-mid" />
        <span className="cal-interval" style={{ left: `${low}%`, width: `${width}%` }} />
        <span className="cal-needle" style={{ left: `${Math.max(0, Math.min(100, result.index))}%` }} />
      </div>
      <div className="cal-axis">
        <span>{t("result.scaleLow")}</span>
        <span>{t("result.scaleMid")}</span>
        <span>{t("result.scaleHigh")}</span>
      </div>
    </div>

    <p className="cal-explain">{t("result.intervalExplain", { low, high })}</p>
    <p className="cal-next">{t(`result.nextStep.${result.band}`)}</p>
    <p className="cal-base">
      {t("result.baseRateNote")}{" "}
      <a className="text-link" href={`/${locale}/methodology#base-rate`}>{t("result.baseRateLink")}<Icon name="arrow" /></a>
    </p>
  </div>;
}

export function ResultHero({ result, mode, at, level = 1, titleRef, top, actions, onPanel }: {
  result: Verdict;
  mode: Mode;
  at: number;
  id?: string;
  level?: 1 | 2;
  titleRef?: RefObject<HTMLHeadingElement | null>;
  top?: ReactNode;
  actions?: ReactNode;
  onPanel: (panel: Panel) => void;
  issue?: boolean;
}) {
  const t = useTranslations();
  const deep = mode === "deep";
  const Title = level === 1 ? "h1" : "h2";
  const band = t(`result.bands.${result.band}`);
  const bold = (chunks: ReactNode) => <b>{chunks}</b>;
  return <section className={cx("result-top", !deep && "quick")} aria-labelledby="result-title">
    <div className="result-copy">
      {top}
      <div className="mode-row">
        <span className="mode-chip"><Icon name={deep ? "layers" : "bolt"} />{t(deep ? "result.deepChip" : "result.quickChip")}</span>
        {actions}
      </div>
      <Title id="result-title" ref={titleRef} tabIndex={-1}>{t("result.title")}</Title>
      {level === 1 ? <h2 className="band-title">{band}</h2> : <h3 className="band-title">{band}</h3>}
      <p className="interp">{t(`result.interpretation.${result.band}`)}</p>
      <p className="reading">
        <span>{t.rich("result.outOf", { index: result.index, b: bold })}</span>
        <span>{t.rich("result.likely", { low: result.interval.low, high: result.interval.high, b: bold })}</span>
        <span>{t("home.count", { n: result.wordCount })}</span>
      </p>
      <div className="why">
        {(["why", "wrong"] as const).map((name) => <button type="button" className="pill" key={name} onClick={() => onPanel(name)}>
          <Icon name={name === "why" ? "question" : "info"} />{t(`result.${name}`)}</button>)}
      </div>
    </div>
    <CalibrationReadout result={result} mode={mode} at={at} testId="gauge-value" />
  </section>;
}

export function Flags({ result }: { result: Verdict }) {
  const t = useTranslations("result");
  if (!result.flags.length) return null;
  return <section className="flags plate" aria-labelledby="flags-title">
    <h2 id="flags-title">{t("flags")}</h2>
    <ul>{result.flags.map((flag) => <li key={flag}>{t(flag)}</li>)}</ul>
  </section>;
}

export function Upsell({ onDeep }: { onDeep: () => void; at: number }) {
  const t = useTranslations("result");
  return <section className="upsell plate" aria-labelledby="upsell-title">
    <div>
      <h2 id="upsell-title">{t("upsellTitle")}</h2>
      <p>{t("upsellBody")}</p>
    </div>
    <button type="button" className="btn btn-primary" onClick={onDeep}><Icon name="layers" />{t("upsellAction")}</button>
  </section>;
}

export function InfoDialog({ panel, dialog }: { panel: Panel; dialog: RefObject<HTMLDialogElement | null> }) {
  const t = useTranslations();
  const locale = useLocale();
  return <dialog ref={dialog} aria-labelledby="panel-title">
    <div className="dialog-head">
      <h2 id="panel-title">{panel === "how" ? t("chrome.how") : t(`result.${panel}`)}</h2>
      <button type="button" className="circle-button" onClick={() => dialog.current?.close()} aria-label={t("chrome.close")}><Icon name="close" /></button>
    </div>
    <p>{panel === "how" ? t("home.howBody") : t(`result.${panel}Body`)}</p>
    <a className="text-link" href={`/${locale}/methodology`}>{t("chrome.methodology")}<Icon name="arrow" /></a>
  </dialog>;
}
