"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useFormatter, useLocale, useTranslations } from "next-intl";
import { useEffect, useRef, useState } from "react";
import type { Transcript, TranscriptionEvent } from "@vibechecker/contracts/transcription";
import { LectureRequestError, lectureEvents, lectureMutation, lectureRequest } from "../../lib/lectures/client";
import { timecode, type ExportFormat } from "../../lib/lectures/export";
import type { MediaRow } from "../../lib/server/transcriptions";
import { Icon } from "../Icons";

type Record = { job: MediaRow; transcript: Transcript | null };
type Tab = "transcript" | "studyNotes" | "translation";

export function LectureDetail({ id }: { id: string }) {
  const t = useTranslations("lectures");
  const locale = useLocale();
  const format = useFormatter();
  const router = useRouter();
  const [record, setRecord] = useState<Record>();
  const [event, setEvent] = useState<TranscriptionEvent>();
  const [refresh, setRefresh] = useState(0);
  const [message, setMessage] = useState("");
  const [expires, setExpires] = useState("");
  const [busy, setBusy] = useState(false);
  const [tab, setTab] = useState<Tab>("transcript");
  const [search, setSearch] = useState("");
  const [exporting, setExporting] = useState(false);
  const [exportFormat, setExportFormat] = useState<ExportFormat>("pdf");
  const dialog = useRef<HTMLDialogElement>(null);
  const library = "/" + locale + "/lectures";
  const path = "/" + id;

  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    let timer: ReturnType<typeof setTimeout> | undefined;
    async function read() {
      const result = await lectureRequest<Record>(path, { signal });
      if (!signal.aborted) setRecord(result);
      return result;
    }
    async function watch() {
      const first = await read();
      if (first.job.status === "complete" || first.job.status === "failed") return;
      let failures = 0;
      while (!signal.aborted) {
        try {
          for await (const update of lectureEvents(id, signal)) {
            if (signal.aborted) return;
            setEvent(update);
            if (update.type === "done" || update.type === "error") {
              await read();
              return;
            }
          }
          // Reconcile with the library when an upstream stream closes without a terminal event.
          const current = await read();
          if (current.job.status === "complete" || current.job.status === "failed") return;
          failures = 0;
        } catch (error) {
          if (signal.aborted) return;
          if (error instanceof LectureRequestError && (error.status === 401 || error.status === 404)) throw error;
          if (++failures >= 3) throw error;
        }
        await new Promise<void>((resolve) => { timer = setTimeout(resolve, failures ? 2500 : 750); });
      }
    }
    void watch().catch((error: unknown) => {
      if (signal.aborted) return;
      setMessage(error instanceof LectureRequestError && error.status === 401 ? "signInRequired"
        : error instanceof LectureRequestError && error.status === 404 ? "missing" : "detailFailed");
    });
    return () => {
      controller.abort();
      clearTimeout(timer);
    };
  }, [id, path, refresh]);

  const { job, transcript } = record ?? {};
  const date = job ? format.dateTime(new Date(job.created_at), { dateStyle: "long" }) : "";
  const title = date ? t("lectureDate", { date }) : t("title");

  async function renew() {
    setBusy(true);
    setMessage("");
    try {
      const result = await lectureMutation<{ expires: string }>("PATCH", path);
      setExpires(result.expires);
    } catch {
      setMessage("renewFailed");
    } finally {
      setBusy(false);
    }
  }

  async function remove() {
    setBusy(true);
    setMessage("");
    dialog.current?.close();
    try {
      await lectureMutation("DELETE", path);
      router.replace(library);
    } catch {
      setMessage("deleteFailed");
      setBusy(false);
    }
  }

  async function exportFile() {
    if (!transcript || !job) return;
    setExporting(true);
    setMessage("");
    try {
      const { exportLecture } = await import("../../lib/lectures/export");
      const blob = await exportLecture(transcript, {
        title, locale, summary: t("summary"), notes: t("notes"), original: t("transcript"), translated: t("translation"),
      }, exportFormat);
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      const suffix = exportFormat === "zh-srt" ? ".zh-HK.srt" : "." + exportFormat;
      link.download = "lecture-" + job.created_at.slice(0, 10) + suffix;
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch {
      setMessage("exportFailed");
    } finally {
      setExporting(false);
    }
  }

  const tabs: Tab[] = ["transcript"];
  if (transcript?.summary || transcript?.notes?.length) tabs.push("studyNotes");
  if (transcript?.zhHK?.length) tabs.push("translation");
  const paragraphs = tab === "translation" ? transcript?.zhHK : transcript?.paragraphs;
  const term = search.trim().toLocaleLowerCase(locale);
  const matches = term ? paragraphs?.filter(({ text }) => text.toLocaleLowerCase(locale).includes(term)) : paragraphs;
  const pending = job?.status === "queued" || job?.status === "processing";
  const progressLabel = event?.type === "stage" || event?.type === "progress"
    ? t("processingStage." + event.stage) : t(job?.status === "queued" ? "job.queued" : "job.processing");

  return <>
    <Link href={library} className="lecture-back"><Icon name="back" />{t("back")}</Link>
    <header className="lecture-header lecture-detail-head">
      <div>
        <h1>{title}</h1>
        {job && <p>{t("minutes", { count: Math.ceil(job.audio_seconds / 60) })} · {t("job." + job.status)}</p>}
      </div>
      {transcript && <div className="lecture-export">
        <label htmlFor="lecture-export-format">{t("exportFormat")}</label>
        <div>
          <select id="lecture-export-format" value={exportFormat} disabled={exporting}
            onChange={(change) => setExportFormat(change.target.value as ExportFormat)}>
            <option value="pdf">PDF</option>
            <option value="docx">DOCX</option>
            <option value="md">{t("markdown")}</option>
            <option value="srt">{t("srt")}</option>
            {transcript.zhHK?.length ? <option value="zh-srt">{t("zhSrt")}</option> : null}
          </select>
          <button type="button" className="btn btn-primary" disabled={exporting} onClick={() => void exportFile()}>
            <Icon name="download" />{t(exporting ? "exporting" : "export")}
          </button>
        </div>
      </div>}
    </header>
    {!record && !message && <p role="status">{t("loading")}</p>}
    {message && <div className="lecture-panel">
      <p role="alert">{t(message)}</p>
      {message === "detailFailed" && <button type="button" className="btn"
        onClick={() => { setMessage(""); setRefresh((n) => n + 1); }}>{t("retry")}</button>}
      {message === "signInRequired" && <Link className="btn btn-primary" href={"/" + locale + "/history"}>{t("signIn")}</Link>}
    </div>}
    {pending && <section className="lecture-panel">
      <h2 role="status">{progressLabel}</h2>
      <progress aria-label={progressLabel} max={100} value={event?.type === "progress" ? event.percent : undefined} />
      <p>{t("background")}</p>
    </section>}
    {job?.status === "failed" && <p className="lecture-panel" role="alert">{t(event?.type === "error" ? "jobError." + event.code : "job.failed")}</p>}
    {job?.status === "complete" && !transcript && <p className="lecture-panel">{t("expired")}</p>}
    {transcript && <section className="lecture-reader">
      {tabs.length > 1 && <div className="lecture-tabs" role="group" aria-label={t("show")}>
        {tabs.map((item) => <button key={item} type="button" aria-pressed={tab === item} onClick={() => setTab(item)}>{t(item)}</button>)}
      </div>}
      <div className="lecture-document">
        <h2>{t(tab)}</h2>
        {tab === "studyNotes" ? <>
          {transcript.summary && <div lang="en"><h3 lang={locale}>{t("summary")}</h3><p>{transcript.summary}</p></div>}
          {transcript.notes?.length ? <div lang="en"><h3 lang={locale}>{t("notes")}</h3>
            <ul>{transcript.notes.map((note, index) => <li key={index}>{note}</li>)}</ul></div> : null}
        </> : <div lang={tab === "translation" ? "zh-HK" : "en"}>
          {paragraphs?.length ? <>
            <div className="lecture-search" lang={locale}>
              <label htmlFor="lecture-search">{t("search")}</label>
              <input id="lecture-search" type="search" value={search} onChange={(change) => setSearch(change.target.value)} />
              {term && <p className="lecture-caption" role="status">{t("matches", { count: matches?.length ?? 0 })}</p>}
            </div>
            {matches?.map(({ startMs, endMs, text }, index) =>
            <div className="lecture-paragraph" key={index}>
              <time dateTime={"PT" + startMs / 1000 + "S"} title={timecode(startMs) + " – " + timecode(endMs)}>{timecode(startMs)}</time>
              <p>{text}</p>
            </div>)}
          </> : <p lang={locale}>{t("noSpeech")}</p>}
        </div>}
      </div>
    </section>}
    {job && <div className="lecture-retention">
      <p role="status">{expires ? t("renewed", { date: format.dateTime(new Date(expires), { dateStyle: "long" }) }) : t(transcript ? "retention" : "removeHint")}</p>
      {transcript && <button type="button" className="btn" disabled={busy} onClick={() => void renew()}>{t("renew")}</button>}
      <button type="button" className="btn" disabled={busy} onClick={() => dialog.current?.showModal()}><Icon name="trash" />{t("delete")}</button>
    </div>}
    <dialog ref={dialog} className="lecture-dialog" aria-labelledby="lecture-delete-title">
      <h2 id="lecture-delete-title">{t("deleteTitle")}</h2>
      <p>{t("deleteBody")}</p>
      <div>
        <button type="button" className="btn" onClick={() => dialog.current?.close()}>{t("cancel")}</button>
        <button type="button" className="btn btn-primary" onClick={() => void remove()}>{t("delete")}</button>
      </div>
    </dialog>
  </>;
}
