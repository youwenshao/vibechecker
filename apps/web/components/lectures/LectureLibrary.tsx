"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useFormatter, useLocale, useTranslations } from "next-intl";
import { useEffect, useState } from "react";
import { LectureRequestError, lectureRequest, type Capability } from "../../lib/lectures/client";
import type { MediaRow } from "../../lib/server/transcriptions";
import { Icon } from "../Icons";
import { LectureUpload } from "./LectureUpload";

type Listing = { rows: MediaRow[]; more: boolean };

export function LectureLibrary() {
  const t = useTranslations("lectures");
  const locale = useLocale();
  const format = useFormatter();
  const router = useRouter();
  const [library, setLibrary] = useState<Listing>();
  const [capability, setCapability] = useState<Capability | null>();
  const [message, setMessage] = useState("");
  const [signedOut, setSignedOut] = useState(false);
  const [refresh, setRefresh] = useState(0);
  const [loadingMore, setLoadingMore] = useState(false);
  const path = "/" + locale + "/lectures";

  useEffect(() => {
    const controller = new AbortController();
    const init = { signal: controller.signal };
    lectureRequest<Listing>("", init).then(setLibrary).catch((error: unknown) => {
      if (controller.signal.aborted) return;
      if (error instanceof LectureRequestError && error.status === 401) setSignedOut(true);
      else setMessage("libraryFailed");
    });
    lectureRequest<{ capability: Capability | null }>("?capabilities=1", init)
      .then((result) => setCapability(result.capability))
      .catch(() => { if (!controller.signal.aborted) setCapability(null); });
    return () => controller.abort();
  }, [refresh]);

  async function more() {
    const cursor = library?.rows.at(-1);
    if (!cursor || !library || loadingMore) return;
    setLoadingMore(true);
    setMessage("");
    try {
      const before = encodeURIComponent(JSON.stringify([cursor.created_at, cursor.id]));
      const next = await lectureRequest<Listing>("?before=" + before);
      const seen = new Set(library.rows.map(({ id }) => id));
      setLibrary({ rows: [...library.rows, ...next.rows.filter(({ id }) => !seen.has(id))], more: next.more });
    } catch {
      setMessage("libraryFailed");
    } finally {
      setLoadingMore(false);
    }
  }

  return <>
    <header className="lecture-header">
      <h1>{t("title")}</h1>
      <p>{t("intro")}</p>
    </header>
    {signedOut && <section className="lecture-panel">
      <p>{t("signInRequired")}</p>
      <Link className="btn btn-primary" href={"/" + locale + "/history"}>{t("signIn")}<Icon name="arrow" /></Link>
    </section>}
    {!library && !signedOut && !message && <p role="status">{t("loading")}</p>}
    {library && capability && <LectureUpload capability={capability} onCreated={(id) => router.push(path + "/" + id)} />}
    {library && capability === null && <p className="lecture-panel">{t("unavailable")}</p>}
    {library && <section className="lecture-library" aria-labelledby="lecture-library-title">
      <h2 id="lecture-library-title">{t("library")}</h2>
      {library.rows.length ? <ul>
        {library.rows.map((job) => <li key={job.id}>
          <Link className="lecture-row" href={path + "/" + job.id}>
            <span className="lecture-row-icon"><Icon name="book" /></span>
            <span><strong>{t("lectureDate", { date: format.dateTime(new Date(job.created_at), { dateStyle: "medium" }) })}</strong>
              <span className="lecture-caption">{format.dateTime(new Date(job.created_at), { timeStyle: "short" })} · {t("minutes", { count: Math.ceil(job.audio_seconds / 60) })}</span>
            </span>
            <span className="lecture-badge" data-status={job.status}>{t("job." + job.status)}</span>
            <Icon name="arrow" />
          </Link>
        </li>)}
      </ul> : <p className="lecture-caption">{t("libraryEmpty")}</p>}
      {library.more && <button type="button" className="btn" disabled={loadingMore} onClick={() => void more()}>{t("more")}</button>}
    </section>}
    {message && <div className="lecture-panel">
      <p role="alert">{t(message)}</p>
      <button type="button" className="btn" onClick={() => { setMessage(""); setRefresh((n) => n + 1); }}>{t("retry")}</button>
    </div>}
  </>;
}
