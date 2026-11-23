"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useFormatter, useLocale, useTranslations } from "next-intl";
import { useEffect, useRef, useState } from "react";
import type { StudyVideoEvent } from "@vibechecker/contracts/study-video";
import type { StudyRow } from "../../lib/server/study";
import { StudyRequestError, studyMutation, studyRequest, watchVideo } from "../../lib/study/client";
import { Icon } from "../Icons";

export function StudyDetail({ id }: { id: string }) {
  const t = useTranslations("videos");
  const locale = useLocale();
  const format = useFormatter();
  const router = useRouter();
  const [job, setJob] = useState<StudyRow>();
  const [event, setEvent] = useState<StudyVideoEvent>();
  const [message, setMessage] = useState("");
  const [refresh, setRefresh] = useState(0);
  const [busy, setBusy] = useState(false);
  const dialog = useRef<HTMLDialogElement>(null);
  const path = "/" + id;
  const library = "/" + locale + "/videos";

  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    let timer: ReturnType<typeof setTimeout> | undefined;
    async function read() {
      const result = await studyRequest<{ job: StudyRow }>(path, { signal });
      if (!signal.aborted) setJob(result.job);
      return result.job.status;
    }
    async function follow() {
      let status = await read();
      let failures = 0;
      while (!signal.aborted && (status === "queued" || status === "processing")) {
        try {
          for await (const update of watchVideo(id, signal)) {
            if (signal.aborted) return;
            setEvent(update);
            if (update.type === "done" || update.type === "error") break;
          }
          failures = 0;
        } catch (error) {
          if (signal.aborted) return;
          if (error instanceof StudyRequestError && error.status === 401) throw error;
          failures++;
        }
        status = await read();
        if (status === "complete" || status === "failed") return;
        if (failures >= 3) throw Error("Stream unavailable");
        await new Promise<void>((resolve) => { timer = setTimeout(resolve, failures ? 2500 : 750); });
      }
    }
    void follow().catch((error: unknown) => {
      if (!signal.aborted) {
        setMessage(error instanceof StudyRequestError && error.status === 401 ? "signInRequired"
          : error instanceof StudyRequestError && error.status === 404 ? "missing" : "requestFailed");
      }
    });
    return () => { controller.abort(); clearTimeout(timer); };
  }, [id, path, refresh]);

  async function download() {
    setBusy(true);
    setMessage("");
    try {
      const { url } = await studyRequest<{ url: string }>(path + "?download=1");
      const link = document.createElement("a");
      link.href = url;
      link.rel = "noreferrer";
      link.referrerPolicy = "no-referrer";
      link.click();
    } catch { setMessage("downloadFailed"); }
    finally { setBusy(false); }
  }

  async function remove() {
    dialog.current?.close();
    setBusy(true);
    setMessage("");
    try {
      await studyMutation("DELETE", path);
      router.replace(library);
    } catch { setMessage("deleteFailed"); setBusy(false); }
  }

  const stage = event?.type === "progress" || event?.type === "stage" ? event.stage : null;
  const progress = event?.type === "progress" ? event.percent : undefined;
  const pending = job?.status === "queued" || job?.status === "processing";
  return <>
    <Link className="lecture-back" href={library}><Icon name="back" />{t("back")}</Link>
    <header className="lecture-header">
      <h1>{job ? t("videoDate", { date: format.dateTime(new Date(job.created_at), { dateStyle: "long" }) }) : t("title")}</h1>
      {job && <p>{t("job." + (pending && stage ? "processing" : job.status))}</p>}
    </header>
    {!job && !message && <p role="status">{t("loading")}</p>}
    {message && <section className="lecture-panel">
      <p role="alert">{t(message)}</p>
      {message === "requestFailed" && <button type="button" className="btn"
        onClick={() => { setMessage(""); setRefresh((n) => n + 1); }}>{t("retry")}</button>}
      {message === "signInRequired" && <Link className="btn btn-primary" href={"/" + locale + "/history"}>{t("signIn")}</Link>}
    </section>}
    {pending && <section className="lecture-panel study-result">
      <div role="status"><h2>{stage ? t("stage." + stage) : t("job." + job.status)}</h2></div>
      <progress max={100} value={progress} aria-label={t("renderProgress")} />
      <p>{t("background")}</p>
    </section>}
    {job?.status === "failed" && <p className="lecture-panel" role="alert">{t("failure." + (job.error_code ?? "render_failed"))}</p>}
    {job?.status === "complete" && <section className="lecture-panel study-result">
      <h2>{t("ready")}</h2>
      <p>{t("downloadHint", {
        duration: t("seconds", { count: Math.ceil((job.duration_ms ?? 0) / 1000) }),
        date: format.dateTime(new Date(job.expires_at), { dateStyle: "medium" }),
      })}</p>
      <button type="button" className="btn btn-primary" disabled={busy} onClick={() => void download()}>
        <Icon name="download" />{t("download")}
      </button>
    </section>}
    {job && <div className="lecture-retention">
      <p>{t("removeHint")}</p>
      <button type="button" className="btn" disabled={busy} onClick={() => dialog.current?.showModal()}>
        <Icon name="trash" />{t("delete")}
      </button>
    </div>}
    <dialog className="lecture-dialog" ref={dialog} aria-labelledby="delete-video-title">
      <h2 id="delete-video-title">{t("deleteTitle")}</h2><p>{t("deleteBody")}</p>
      <div>
        <button type="button" className="btn" onClick={() => dialog.current?.close()}>{t("cancel")}</button>
        <button type="button" className="btn btn-primary" onClick={() => void remove()}>{t("delete")}</button>
      </div>
    </dialog>
  </>;
}
