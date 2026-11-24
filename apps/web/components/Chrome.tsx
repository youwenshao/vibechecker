"use client";
import { correspondingSourceUrl } from "@vibechecker/server-kit/source";
import type { ReactNode } from "react";
import { usePathname } from "next/navigation";
import { useLocale, useTranslations } from "next-intl";
import { Icon } from "./Icons";
import { StampedMark } from "./Marks";

const sourceUrl = correspondingSourceUrl(process.env.NEXT_PUBLIC_CORRESPONDING_SOURCE_URL);
const plannerEnabled = process.env.NEXT_PUBLIC_AUTOCUSIS_ENABLED === "1";
const plannerPreviewHost = process.env.NEXT_PUBLIC_AUTOCUSIS_PREVIEW_HOST ?? "";
const plannerOrigin = /^[a-z0-9-]+\.vercel\.app$/.test(plannerPreviewHost)
  ? `https://${plannerPreviewHost}`
  : "https://autocusis.vibechecker.io";

export function Wordmark({ href, label }: { href?: string; label?: string }) {
  const t = useTranslations("chrome");
  const body = <>{t("brand")}<span className="dot"><StampedMark /></span></>;
  return href ? <a className="wordmark" href={href} aria-label={label}>{body}</a> : <span className="wordmark">{body}</span>;
}

export function Masthead({ current }: { current?: "history" | "methodology" }) {
  const t = useTranslations("chrome");
  const locale = useLocale();
  const other = locale === "en" ? "zh-HK" : "en";
  const path = usePathname() ?? "";
  const switched = /^\/(en|zh-HK)(?=\/|$)/.test(path) ? path.replace(/^\/(en|zh-HK)/, "/" + other) : "/" + other;
  const here = (page: typeof current) => (page === current ? "page" : undefined);
  return <header className="site-head wrap">
    <Wordmark href={"/" + locale} label={t("home")} />
    <nav className="nav" aria-label={t("nav")}>
      {plannerEnabled && (
        <a
          className="planner-link"
          href={`${plannerOrigin}/${locale}`}
          hrefLang={locale}
          referrerPolicy="no-referrer"
        >
          {t("planner")}<Icon name="arrow" />
        </a>
      )}
      <a href={`/${locale}/history`} aria-current={here("history")}><Icon name="clock" />{t("history")}</a>
      <a href={`/${locale}/methodology`} aria-current={here("methodology")}><Icon name="book" />{t("methodology")}</a>
      <a href={switched} lang={other} hrefLang={other}><Icon name="globe" />{t("locale")}</a>
    </nav>
    <span className="beta"><span className="dot"><StampedMark /></span>{t("beta")}</span>
  </header>;
}

export function SiteFooter({ quota, children }: { quota?: ReactNode; children?: ReactNode }) {
  const t = useTranslations();
  const locale = useLocale();
  return <footer className="site-foot">
    {quota && <div className="wrap foot-grid"><div className="foot-quota">{quota}</div></div>}
    <div className="wrap foot-base">
      <Wordmark />
      <p>{t("chrome.foot")}</p>
      <nav className="foot-nav" aria-label={t("chrome.footer")}>
        <a href={`/${locale}/privacy`}>{t("policy.privacy")}</a>
        <a href={`/${locale}/terms`}>{t("policy.terms")}</a>
        {sourceUrl ? <a href={sourceUrl}>{t("chrome.source")}</a> : null}
        {children}
      </nav>
    </div>
  </footer>;
}
