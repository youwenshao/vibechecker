"use client";
import type { ReactNode } from "react";
import { useLocale, useTranslations } from "next-intl";
import type { Mode } from "@vibechecker/contracts";
import { Icon } from "./Icons";
import { Riso } from "./Marks";

export const SAMPLE_ESSAY = [
  "Urban planners increasingly argue that expanding bus rapid transit reduces commuter emissions more reliably than subsidizing private electric vehicles. However, in many densely built cities, fragmented depot infrastructure undermines this promise before a single bus leaves the terminal. When municipal agencies purchase electric fleets without coordinating substation upgrades with local utilities, charging bottlenecks force schedulers to keep diesel reserves on peak routes.",
  "Consider how peak cooling demand overlaps with evening transit schedules in subtropical corridors. During humid summer afternoons, air-conditioned feeder buses consume noticeably more battery capacity per kilometer than manufacturer brochures project under temperate test conditions. Consequently, route supervisors either shorten express loops or insert midday layovers that frustrate riders who depend on predictable headways. This operational gap rarely appears in high-level decarbonization pledges, yet it explains why ridership recovers unevenly after fleet modernization.",
  "A more durable strategy pairs vehicle procurement with neighborhood micro-grids and shaded waiting bays along heat-exposed avenues. Planting mature canopy trees along concrete medians lowers ambient street temperatures by several degrees, reducing HVAC draw while buses board passengers. At the same time, publishing route-level reliability audits allows commuters and city councils to distinguish genuine schedule gains from cosmetic fleet announcements.",
  "Public-health surveys from humid districts reinforce this operational view. When shelter wait times exceed twelve minutes in direct afternoon glare, older residents and shift workers disproportionately abandon surface feeder routes for private ride-hailing trips. Shading depots and synchronizing feeder headways with trunk rail arrivals therefore function as both climate adaptation and equity policy, turning bus procurement from a symbolic photo opportunity into durable daily infrastructure.",
  "Ultimately, cleaner urban mobility depends less on headline vehicle counts than on unglamorous coordination between electrical engineers, transit schedulers, and street-design teams. Cities that treat charging capacity, thermal comfort, and transparent service metrics as a single civic system deliver faster commutes alongside measurable emissions cuts. Ignoring those institutional seams leaves commuters stranded between ambitious climate targets and stagnant daily service.",
].join("\n\n");

export function HomeTitle() {
  const t = useTranslations("home");
  const locale = useLocale();
  const label = t.markup("title", { br: () => (locale.startsWith("zh") ? "" : " "), nw: (chunks) => chunks, o: (chunks) => chunks });
  const rendered = t.rich("title", {
    br: () => <br />,
    nw: (chunks: ReactNode) => <span className="nw">{chunks}</span>,
    o: (chunks: ReactNode) => chunks,
  });
  return <Riso as="h1" className="home-title" label={label} ghost={rendered}>{rendered}</Riso>;
}

export function SampleCard({
  mode,
  hasText = false,
  onLoadSample,
}: {
  mode: Mode;
  hasText?: boolean;
  onLoadSample?: () => void;
}) {
  const t = useTranslations("home");
  const r = useTranslations("result");
  const deep = mode === "deep";
  return <aside className="home-side" aria-label={t("sampleLabel")}>
    <div className="studio-brief plate">
      <h2 className="brief-title">{t("samplePreviewTitle")}</h2>
      <div className="brief-readout" aria-hidden="true">
        <div className="brief-score-row">
          <div className="brief-score"><strong>62</strong><span>/100</span></div>
          <span className="cal-band" data-band="mixed">{t("samplePreviewBand")}</span>
        </div>
        <div className="cal-track">
          <span className="cal-zone cal-zone-mid" />
          <span className="cal-interval" style={{ left: "48%", width: "27%" }} />
          <span className="cal-needle" style={{ left: "62%" }} />
        </div>
        <p className="brief-range">{t("samplePreviewRange")}</p>
      </div>
      <dl className="brief-specs">
        <div>
          <dt>{t("sampleWordsLabel")}</dt>
          <dd>{t(deep ? "sampleDeepWords" : "sampleQuickWords")}</dd>
        </div>
        <div>
          <dt>{t("sampleSignalsLabel")}</dt>
          <dd>{t(deep ? "sampleDeepSignals" : "sampleQuickSignals")}</dd>
        </div>
        <div>
          <dt>{t("sampleLensesLabel")}</dt>
          <dd>{t(deep ? "sampleDeepLenses" : "sampleQuickLenses")}</dd>
        </div>
        <div>
          <dt>{t("sampleCoachLabel")}</dt>
          <dd>{t(deep ? "sampleDeepCoach" : "sampleQuickCoach")}</dd>
        </div>
      </dl>
      {!hasText && onLoadSample && <button type="button" className="btn btn-quiet brief-sample-btn" onClick={onLoadSample}>
        <Icon name="pen" />{t("trySample")}</button>}
    </div>
    <p className="side-cap">{t.rich(deep ? "sampleDeep" : "sampleQuick", { b: (chunks) => <b>{chunks}</b> })}</p>
    <p className="side-cap side-caution">{r("passNotProof")}</p>
  </aside>;
}

export function DoorSteps() {
  const t = useTranslations("home");
  const steps = [
    { num: "01", title: t("step1Title"), body: t("step1Body") },
    { num: "02", title: t("step2Title"), body: t("step2Body") },
    { num: "03", title: t("step3Title"), body: t("step3Body") },
  ];
  return <section className="below" aria-label={t("stepsLabel")}>
    {steps.map((step) => <article className="step plate" key={step.num}>
      <span className="step-num" aria-hidden="true">{step.num}</span>
      <h2>{step.title}</h2>
      <p>{step.body}</p>
    </article>)}
  </section>;
}
