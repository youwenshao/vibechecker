"use client";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { usePathname, useRouter } from "next/navigation";
import { useLocale, useTranslations } from "next-intl";
import { Icon } from "./Icons";
import { StampedMark } from "./Marks";

export type NavSection =
  | "check"
  | "spaceship"
  | "lecture"
  | "autocusis"
  | "history"
  | "methodology"
  | "admin";

export function Wordmark({ href, label }: { href?: string; label?: string }) {
  const t = useTranslations("chrome");
  const body = (
    <>
      {t("brand")}
      <span className="dot">
        <StampedMark />
      </span>
    </>
  );
  return href ? (
    <a className="wordmark" href={href} aria-label={label}>
      {body}
    </a>
  ) : (
    <span className="wordmark">{body}</span>
  );
}

export function GoogleNotice() {
  const t = useTranslations("home");
  return (
    <p className="google-notice">
      {t.rich("googleNotice", {
        link: (chunks) => <a href={t("privacyUrl")}>{chunks}</a>,
      })}
    </p>
  );
}

export function Masthead({ current, staff = false }: { current?: NavSection; staff?: boolean }) {
  const t = useTranslations("chrome");
  const locale = useLocale();
  const router = useRouter();
  const other = locale === "en" ? "zh-HK" : "en";
  const path = usePathname() ?? "";
  const switched = /^\/(en|zh-HK)(?=\/|$)/.test(path)
    ? path.replace(/^\/(en|zh-HK)/, "/" + other)
    : "/" + other;
  const here = (page: NavSection) => (page === current ? "page" : undefined);

  const cmdDialog = useRef<HTMLDialogElement>(null);
  const [query, setQuery] = useState("");

  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        if (cmdDialog.current?.open) cmdDialog.current.close();
        else {
          setQuery("");
          cmdDialog.current?.showModal();
        }
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const entries = [
    { href: `/${locale}`, label: t("check"), tag: t("alphaTag") },
    { href: `/${locale}/spaceship`, label: t("spaceship"), tag: t("alphaTag") },
    { href: `/${locale}/lecture`, label: t("lecture"), tag: t("previewTag") },
    { href: `/${locale}/autocusis`, label: t("autocusis"), tag: t("previewTag") },
    { href: `/${locale}/history`, label: t("history"), tag: t("alphaTag") },
    { href: `/${locale}/methodology`, label: t("methodology"), tag: "PDF / Eval" },
    ...(staff ? [{ href: `/${locale}/admin`, label: t("admin"), tag: "Ops" }] : []),
  ];
  const filtered = entries.filter((item) =>
    item.label.toLowerCase().includes(query.trim().toLowerCase()),
  );

  return (
    <header className="site-head wrap">
      <Wordmark href={"/" + locale} label={t("home")} />
      <nav className="studio-nav" aria-label={t("studioNav")}>
        <a href={`/${locale}`} aria-current={here("check")}>
          <Icon name="pen" />
          {t("check")}
        </a>
        <a href={`/${locale}/spaceship`} aria-current={here("spaceship")}>
          <Icon name="sliders" />
          {t("spaceship")}
          <span className="nav-pill">{t("alphaTag")}</span>
        </a>
        <a href={`/${locale}/lecture`} aria-current={here("lecture")}>
          <Icon name="video" />
          {t("lecture")}
          <span className="nav-pill">{t("previewTag")}</span>
        </a>
        <a href={`/${locale}/autocusis`} aria-current={here("autocusis")}>
          <Icon name="calendar" />
          {t("autocusis")}
          <span className="nav-pill">{t("previewTag")}</span>
        </a>
      </nav>
      <div className="head-tools">
        <nav className="nav" aria-label={t("nav")}>
          <a href={`/${locale}/history`} aria-current={here("history")}>
            <Icon name="clock" />
            {t("history")}
          </a>
          <a href={`/${locale}/methodology`} aria-current={here("methodology")}>
            <Icon name="book" />
            {t("methodology")}
          </a>
          {staff && (
            <a href={`/${locale}/admin`} aria-current={here("admin")}>
              <Icon name="shield" />
              {t("admin")}
            </a>
          )}
          <a href={switched} lang={other} hrefLang={other}>
            <Icon name="globe" />
            {t("locale")}
          </a>
        </nav>
        <button
          type="button"
          className="cmdk-btn"
          aria-label={t("cmdk")}
          onClick={() => {
            setQuery("");
            cmdDialog.current?.showModal();
          }}
        >
          <Icon name="command" />
          <span>K</span>
        </button>
        <span className="beta">
          <span className="dot">
            <StampedMark />
          </span>
          {t("alphaTag")}
        </span>
      </div>
      <dialog ref={cmdDialog} className="cmdk-dialog" aria-label={t("cmdk")}>
        <div className="cmdk-head">
          <Icon name="compass" />
          <input
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder={t("cmdkPlaceholder")}
            aria-label={t("cmdkPlaceholder")}
          />
          <button
            type="button"
            className="circle-button"
            onClick={() => cmdDialog.current?.close()}
            aria-label={t("close")}
          >
            <Icon name="close" />
          </button>
        </div>
        <div className="cmdk-list">
          {filtered.length ? (
            filtered.map((item) => (
              <button
                type="button"
                className="cmdk-item"
                key={item.href}
                onClick={() => {
                  cmdDialog.current?.close();
                  router.push(item.href);
                }}
              >
                <span>{item.label}</span>
                <span>{item.tag}</span>
              </button>
            ))
          ) : (
            <p className="cmdk-empty">{t("cmdkEmpty")}</p>
          )}
        </div>
      </dialog>
    </header>
  );
}

export function SiteFooter({
  quota,
  colophon,
  children,
}: {
  quota?: ReactNode;
  colophon?: ReactNode;
  children?: ReactNode;
}) {
  const t = useTranslations();
  const locale = useLocale();
  return (
    <footer className="site-foot">
      {quota && (
        <div className="wrap foot-grid">
          <div className="foot-quota">{quota}</div>
        </div>
      )}
      <div className="wrap foot-base">
        <Wordmark />
        <p>{t("chrome.foot")}</p>
        <nav className="foot-nav" aria-label={t("chrome.footer")}>
          <a href={`/${locale}/privacy`}>{t("policy.privacy")}</a>
          <a href={`/${locale}/terms`}>{t("policy.terms")}</a>
          {children}
        </nav>
      </div>
      {colophon && <div className="wrap foot-colophon">{colophon}</div>}
    </footer>
  );
}
