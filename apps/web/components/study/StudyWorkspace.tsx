"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useFormatter, useLocale, useTranslations } from "next-intl";
import { useEffect, useState } from "react";
import type { StudyCapability } from "@vibechecker/contracts/study-video";
import type { StudyRow } from "../../lib/server/study";
import { StudyRequestError, studyRequest } from "../../lib/study/client";
import { StudyEditor } from "./StudyEditor";
import { Icon } from "../Icons";

type Listing = { rows: StudyRow[]; more: boolean; capability: StudyCapability | null };

export function StudyWorkspace() {
  const t = useTranslations("videos");
  const locale = useLocale();
  const format = useFormatter();
  const router = useRouter();
  const [listing, setListing] = useState<Listing>();
  const [message, setMessage] = useState("");
  const [refresh, setRefresh] = useState(0);
  const [loadingMore, setLoadingMore] = useState(false);
  const path = "/" + locale + "/videos";

  useEffect(() => {
    const controller = new AbortController();
    studyRequest<Listing>("", { signal: controller.signal }).then(setListing).catch((error: unknown) => {
      if (!controller.signal.aborted) {
        setMessage(error instanceof StudyRequestError && error.status === 401 ? "signInRequired" : "requestFailed");
      }
    });
    return () => controller.abort();
  }, [refresh]);

  async function more() {
    const cursor = listing?.rows.at(-1);
    if (!cursor || !listing || loadingMore) return;
    setLoadingMore(true);
    setMessage("");
    try {
      const query = encodeURIComponent(JSON.stringify([cursor.created_at, cursor.id]));
      const next = await studyRequest<Listing>("?before=" + query);
      setListing({ ...listing, more: next.more, rows: [...listing.rows, ...next.rows] });
    } catch {
      setMessage("requestFailed");
    } finally {
      setLoadingMore(false);
    }
  }

  return <>
    <header className="lecture-header"><h1>{t("title")}</h1><p>{t("intro")}</p></header>
    {!listing && !message && <p role="status">{t("loading")}</p>}
    {message && <section className="lecture-panel">
      <p role="alert">{t(message)}</p>
      {message === "signInRequired" ? <Link className="btn btn-primary" href={"/" + locale + "/history"}>{t("signIn")}</Link>
        : <button type="button" className="btn" onClick={() => { setMessage(""); setRefresh((n) => n + 1); }}>{t("retry")}</button>}
    </section>}
    {listing?.capability && <StudyEditor capability={listing.capability}
      preferred={locale === "zh-HK" ? "zh-HK" : "en"} onCreated={(id) => router.push(path + "/" + id)} />}
    {listing && !listing.capability && <p className="lecture-panel">{t("unavailable")}</p>}
    {listing && <section className="lecture-library" aria-labelledby="video-library-title">
      <h2 id="video-library-title">{t("library")}</h2>
      {listing.rows.length ? <ul>
        {listing.rows.map((row) => <li key={row.id}>
          <Link className="lecture-row" href={path + "/" + row.id}>
            <span className="lecture-row-icon"><Icon name="film" /></span>
            <span><strong>{t("videoDate", { date: format.dateTime(new Date(row.created_at), { dateStyle: "medium" }) })}</strong>
              <span className="lecture-caption">{row.duration_ms
                ? t("seconds", { count: Math.ceil(row.duration_ms / 1000) })
                : format.dateTime(new Date(row.created_at), { timeStyle: "short" })}</span>
            </span>
            <span className="lecture-badge" data-status={row.status}>{t("job." + row.status)}</span>
            <Icon name="arrow" />
          </Link>
        </li>)}
      </ul> : <p className="lecture-caption">{t("libraryEmpty")}</p>}
      {listing.more && <button type="button" className="btn" disabled={loadingMore} onClick={() => void more()}>{t("more")}</button>}
    </section>}
  </>;
}
