"use client";

import { useTranslations } from "next-intl";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { AudioLimitError, encodeLecture, type EncodedAudio } from "../../lib/lectures/audio";
import { extractGlossary, glossaryTerms } from "../../lib/lectures/glossary";
import { LectureRequestError, lectureMutation, uploadLecture, type Capability, type UploadSession, type UploadTicket } from "../../lib/lectures/client";
import { Icon } from "../Icons";
import { Verification } from "../Verification";

type Stage = "converting" | "uploading" | "submitting";

export function LectureUpload({ capability, onCreated }: { capability: Capability; onCreated: (id: string) => void }) {
  const t = useTranslations("lectures");
  const [file, setFile] = useState<File>();
  const [audio, setAudio] = useState<EncodedAudio>();
  const [terms, setTerms] = useState("");
  const [extracting, setExtracting] = useState(false);
  const [summary, setSummary] = useState(true);
  const [translation, setTranslation] = useState(false);
  const [permission, setPermission] = useState(false);
  const [stage, setStage] = useState<Stage>();
  const [part, setPart] = useState(0);
  const [message, setMessage] = useState("");
  const [token, setToken] = useState("");
  const [challenge, setChallenge] = useState(0);
  const [ticketReady, setTicketReady] = useState(false);
  const pending = useRef<UploadSession>(null);
  const request = useRef<AbortController>(null);

  useEffect(() => () => request.current?.abort(), []);

  async function choose(next?: File) {
    request.current?.abort();
    pending.current = null;
    setTicketReady(false);
    setFile(next);
    setAudio(undefined);
    setMessage("");
    setStage(undefined);
    if (!next) return;
    const controller = new AbortController();
    request.current = controller;
    setStage("converting");
    setPart(0);
    try {
      const converted = await encodeLecture(next, controller.signal, setPart);
      if (!controller.signal.aborted) setAudio(converted);
    } catch (error) {
      if (!controller.signal.aborted) setMessage(error instanceof AudioLimitError ? "audioLimit" : "audioUnreadable");
    } finally {
      if (request.current === controller) setStage(undefined);
    }
  }

  async function loadGlossary(next?: File) {
    if (!next) return;
    setExtracting(true);
    setMessage("");
    try {
      const suggested = await extractGlossary(next);
      if (suggested.length) setTerms((current) => glossaryTerms(current + "\n" + suggested.join("\n")).join("\n"));
      else setMessage("glossaryEmpty");
    } catch {
      setMessage("glossaryFailed");
    } finally {
      setExtracting(false);
    }
  }

  async function send(event: FormEvent) {
    event.preventDefault();
    if (!audio || stage || !permission || (!pending.current && !token)) return;
    const controller = new AbortController();
    request.current = controller;
    setMessage("");
    setPart(0);
    setStage("uploading");
    try {
      if (!pending.current) {
        const ticket = await lectureMutation<UploadTicket>("POST", "", {
          action: "prepare", durationMs: audio.durationMs, turnstileToken: token,
        }, controller.signal);
        pending.current = { ticket };
        setTicketReady(true);
      }
      const session = pending.current;
      if (!session.uploaded) {
        await uploadLecture(audio.blob, session, controller.signal, setPart);
        session.uploaded = true;
      }
      setStage("submitting");
      const result = await lectureMutation<{ jobId: string }>("POST", "", {
        action: "submit", jobId: session.ticket.jobId, receipt: session.ticket.receipt,
        durationMs: audio.durationMs, glossary: glossaryTerms(terms),
        options: { summaryAndNotes: summary, translateZhHK: translation },
      }, controller.signal);
      onCreated(result.jobId);
    } catch (error) {
      if (controller.signal.aborted) return;
      if (error instanceof LectureRequestError) {
        if (["upload_ticket_expired", "audio_missing", "job_conflict"].includes(error.code)) {
          pending.current = null;
          setTicketReady(false);
        }
        setMessage({
          quota_exceeded: "quotaExceeded", auth_required: "signInRequired", turnstile: "turnstileFailed",
          media_unavailable: "unavailable", upload_ticket_expired: "ticketExpired",
        }[error.code] ?? "uploadFailed");
      } else setMessage("uploadFailed");
      if (!pending.current) setChallenge((previous) => previous + 1);
    } finally {
      if (request.current === controller) setStage(undefined);
    }
  }

  const percent = Math.round(Math.max(0, Math.min(1, part)) * 100);
  const processors = [capability.primary, capability.fallback].map((name) => t("processor." + name.replace(".", "-"))).join(" / ");
  return <form onSubmit={send} className="lecture-upload">
    <section className="lecture-recording">
      <h2>{t("newLecture")}</h2>
      <p>{t("recordingHint")}</p>
      <label className="lecture-file">
        <span><Icon name="attach" />{t("recordingLabel")}</span>
        <input type="file" accept="audio/*,video/*,.m4a,.mp3,.wav,.mp4,.mkv,.flac,.ogg,.opus,.webm" disabled={Boolean(stage)}
          onChange={(event) => void choose(event.currentTarget.files?.[0])} />
      </label>
      <div className="lecture-caption" aria-live="polite">
        {file && audio && <span>{t("recordingReady", { minutes: Math.ceil(audio.durationMs / 60000) })}</span>}
        {stage && <span>{t(stage)}</span>}
      </div>
      {stage && stage !== "submitting" && <>
        <progress aria-label={t(stage)} value={percent} max={100} />
        <button type="button" className="btn" onClick={() => request.current?.abort()}>{t("cancel")}</button>
      </>}
    </section>

    <div className="lecture-settings">
      <fieldset disabled={Boolean(stage && stage !== "converting")}>
        <legend>{t("options")}</legend>
        <label className="lecture-check"><input type="checkbox" checked={summary} onChange={(event) => setSummary(event.target.checked)} />{t("includeNotes")}</label>
        <label className="lecture-check"><input type="checkbox" checked={translation} onChange={(event) => setTranslation(event.target.checked)} />{t("includeTranslation")}</label>
      </fieldset>
      <details className="lecture-glossary">
        <summary>{t("glossary")}</summary>
        <p id="glossary-hint">{t("glossaryHint")}</p>
        <label className="lecture-file">
          <span>{t("sourceLabel")}</span>
          <input type="file" accept=".pdf,.pptx,.txt" disabled={extracting || Boolean(stage)}
            onChange={(event) => void loadGlossary(event.currentTarget.files?.[0])} />
        </label>
        {extracting && <p role="status">{t("extracting")}</p>}
        <label htmlFor="lecture-terms">{t("termsLabel")}</label>
        <textarea id="lecture-terms" rows={3} aria-describedby="glossary-hint" maxLength={12100}
          value={terms} onChange={(event) => setTerms(event.target.value)} disabled={extracting || Boolean(stage)} />
      </details>
    </div>

    <div className="lecture-submit">
      <p>{t("processingDisclosure", { processors })}</p>
      <label className="lecture-check"><input type="checkbox" required checked={permission} onChange={(event) => setPermission(event.target.checked)} />{t("permission")}</label>
      {audio && permission && !ticketReady && <Verification key={challenge} mode="transcriptions" onToken={setToken} />}
      <button type="submit" className="btn btn-primary" disabled={!audio || !permission || !ticketReady && !token || extracting || Boolean(stage)}>
        {ticketReady && !stage ? t("retryUpload") : t("create")}<Icon name="arrow" />
      </button>
      {message && <p className="lecture-message" role="alert">{t(message)}</p>}
    </div>
  </form>;
}
