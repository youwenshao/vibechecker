"use client";

import { useFormatter, useTranslations } from "next-intl";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { Storyboard, type StudyVisual } from "@vibechecker/contracts/storyboard";
import type { StudyCapability } from "@vibechecker/contracts/study-video";
import { LectureRequestError, lectureRequest } from "../../lib/lectures/client";
import type { MediaRow } from "../../lib/server/transcriptions";
import { StudyRequestError, studyMutation } from "../../lib/study/client";
import { Icon } from "../Icons";
import { Verification } from "../Verification";

type Listing = { rows: MediaRow[]; more: boolean };
type Source = "topic" | "text" | "transcript";
const errors: Record<string, string> = {
  quota_exceeded: "quota", language_unavailable: "languageUnavailable",
  transcript_unavailable: "transcriptUnavailable", draft_failed: "draftFailed",
  draft_exists: "draftFailed", turnstile: "verification", auth_required: "signInRequired",
};

function visualDetail(visual: StudyVisual) {
  switch (visual.type) {
    case "axes": return visual.xLabel + " / " + visual.yLabel;
    case "functionPlot": return visual.xLabel + " / " + visual.yLabel;
    case "equation": return visual.expression;
    case "labelledBox": return visual.label + " · " + visual.body;
    case "arrow": return visual.source + " → " + visual.destination;
    case "numberLine": return visual.label;
    case "barChart": return visual.yLabel;
    case "highlight": return visual.term;
    case "text": return visual.text;
  }
}

export function StudyEditor({ capability: initialCapability, preferred, onCreated }: {
  capability: StudyCapability; preferred: Storyboard["locale"]; onCreated: (id: string) => void;
}) {
  const t = useTranslations("videos");
  const format = useFormatter();
  const [updatedCapability, setUpdatedCapability] = useState<StudyCapability>();
  const capability = updatedCapability ?? initialCapability;
  const [source, setSource] = useState<Source>("topic");
  const [language, setLanguage] = useState(capability.locales.includes(preferred) ? preferred : capability.locales[0]);
  const [topic, setTopic] = useState("");
  const [sourceText, setSourceText] = useState("");
  const [lecture, setLecture] = useState("");
  const [lectures, setLectures] = useState<Listing>();
  const [loadingLectures, setLoadingLectures] = useState(false);
  const [board, setBoard] = useState<Storyboard>();
  const [permission, setPermission] = useState(false);
  const [challenge, setChallenge] = useState(0);
  const [token, setToken] = useState("");
  const [working, setWorking] = useState<"drafting" | "rendering">();
  const [message, setMessage] = useState("");
  const request = useRef<AbortController>(null);
  const renderId = useRef("");
  const heading = useRef<HTMLHeadingElement>(null);

  useEffect(() => () => request.current?.abort(), []);
  useEffect(() => { if (board) heading.current?.focus(); }, [board?.title]);

  async function loadLectures() {
    setLoadingLectures(true);
    setMessage("");
    try {
      const cursor = lectures?.rows.at(-1);
      const before = cursor ? "?before=" + encodeURIComponent(JSON.stringify([cursor.created_at, cursor.id])) : "";
      const next = await lectureRequest<Listing>(before);
      setLectures({ more: next.more, rows: [...(lectures?.rows ?? []), ...next.rows] });
    } catch (error) {
      setMessage(error instanceof LectureRequestError && error.status === 401 ? "signInRequired" : "transcriptsFailed");
    } finally { setLoadingLectures(false); }
  }

  function choose(kind: Source) {
    setSource(kind);
    if (kind === "transcript" && !lectures && !loadingLectures) void loadLectures();
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!permission || !token || working) return;
    const controller = new AbortController();
    request.current = controller;
    setMessage("");
    let submitted = false;
    try {
      if (!board) {
        setWorking("drafting");
        const payload = source === "transcript" ? { kind: source, id: lecture }
          : { kind: source, text: source === "topic" ? topic : sourceText };
        const result = await studyMutation<{ storyboard: Storyboard }>("POST", "", {
          action: "draft", draftId: crypto.randomUUID(), locale: language, source: payload,
          permission, turnstileToken: token,
        }, controller.signal);
        setBoard(Storyboard.parse(result.storyboard));
        setPermission(false);
        renderId.current = crypto.randomUUID();
      } else {
        if (!Storyboard.safeParse(board).success) {
          setMessage("invalidNarration");
          return;
        }
        setWorking("rendering");
        const result = await studyMutation<{ jobId: string }>("POST", "", {
          action: "render", jobId: renderId.current, storyboard: board, narrationProvider: capability.provider,
          permission, turnstileToken: token,
        }, controller.signal);
        submitted = true;
        onCreated(result.jobId);
      }
    } catch (error) {
      if (!controller.signal.aborted) {
        if (board && error instanceof StudyRequestError && error.capability) {
          const current = error.capability;
          setUpdatedCapability(current);
          setPermission(false);
          if (!current.locales.includes(language)) setLanguage(current.locales[0]);
          setMessage(current.locales.includes(board.locale) ? "providerChanged" : "languageUnavailable");
        } else {
          setMessage(error instanceof StudyRequestError ? errors[error.code] ?? "requestFailed" : "requestFailed");
        }
      }
    } finally {
      if (!controller.signal.aborted && !submitted) {
        setToken("");
        setChallenge((count) => count + 1);
        setWorking(undefined);
      }
    }
  }

  function edit(index: number, narration: string) {
    if (!board) return;
    renderId.current = crypto.randomUUID();
    setBoard({ ...board, scenes: board.scenes.map((scene, i) => i === index ? { ...scene, narration } : scene) });
  }

  const available = lectures?.rows.filter(({ status }) => status === "complete") ?? [];
  const valid = board ? capability.locales.includes(board.locale) && board.scenes.every((scene) => scene.narration.trim())
    : source === "transcript" ? lecture : source === "topic" ? topic.trim() : sourceText.trim();
  return <form className="lecture-upload" onSubmit={submit}>
    {board ? <section className="lecture-recording">
      <h2 tabIndex={-1} ref={heading} lang={board.locale}>{board.title}</h2>
      <p>{t("review", { seconds: board.scenes.reduce((sum, scene) => sum + scene.seconds, 0) })}</p>
      <ol className="study-scenes">
        {board.scenes.map((scene, index) => <li key={index}>
          <div className="study-scene-heading">
            <h3>{t("scene", { number: index + 1 })}</h3>
            <span className="lecture-badge">{t("visual." + scene.visual.type)} · {t("seconds", { count: scene.seconds })}</span>
          </div>
          <p lang={board.locale}>{visualDetail(scene.visual)}</p>
          <label htmlFor={"narration-" + index}>{t("narration", { number: index + 1 })}</label>
          <textarea id={"narration-" + index} lang={board.locale} maxLength={280} rows={3} disabled={Boolean(working)} required
            value={scene.narration} onChange={(event) => edit(index, event.target.value)} />
        </li>)}
      </ol>
      <button type="button" className="btn" disabled={Boolean(working)} onClick={() => {
        setBoard(undefined); setMessage(""); setPermission(false);
      }}><Icon name="back" />{t("changeSource")}</button>
    </section> : <section className="lecture-recording">
      <h2>{t("newVideo")}</h2>
      <fieldset disabled={Boolean(working)} className="study-source">
        <legend>{t("source")}</legend>
        <div>
          {(["topic", "text", "transcript"] as const).map((kind) =>
            <label className="lecture-check" key={kind}>
              <input name="study-source" type="radio" checked={source === kind} onChange={() => choose(kind)} />{t(kind)}
            </label>,
          )}
        </div>
        {source === "topic" && <label>{t("topicLabel")}
          <input type="text" required maxLength={240} value={topic} onChange={(event) => setTopic(event.target.value)} />
        </label>}
        {source === "text" && <label>{t("textLabel")}
          <textarea required maxLength={36000} rows={6} value={sourceText} onChange={(event) => setSourceText(event.target.value)} />
        </label>}
        {source === "transcript" && <>
          <label>{t("transcriptLabel")}
            <select required value={lecture} onChange={(event) => setLecture(event.target.value)}>
              <option value="">{t("selectLecture")}</option>
              {available.map((row) => <option key={row.id} value={row.id}>{format.dateTime(new Date(row.created_at), {
                dateStyle: "medium", timeStyle: "short",
              })}</option>)}
            </select>
          </label>
          {loadingLectures ? <p role="status">{t("loadingLectures")}</p>
            : lectures?.more || !lectures ? <button type="button" className="btn" onClick={() => void loadLectures()}>{t("moreLectures")}</button>
            : available.length === 0 ? <p>{t("noLectures")}</p> : null}
        </>}
        <label>{t("language")}
          <select value={language} onChange={(event) => setLanguage(event.target.value as Storyboard["locale"])}>
            {capability.locales.map((value) => <option key={value} value={value}>{t(value === "en" ? "english" : "cantonese")}</option>)}
          </select>
        </label>
      </fieldset>
    </section>}

    <div className="lecture-submit">
      <p>{t(board ? `renderNotice.${capability.provider}` : "draftNotice")}</p>
      <p className="lecture-caption">{t(board ? "renderLimit" : "draftLimit", {
        count: board ? capability.monthlyRenders : capability.monthlyDrafts,
      })}</p>
      <label className="lecture-check">
        <input type="checkbox" required checked={permission} disabled={Boolean(working)}
          onChange={(event) => setPermission(event.target.checked)} />{t(board ? "renderPermission" : "permission")}
      </label>
      {permission && <Verification key={challenge} mode="study_videos" onToken={setToken} />}
      <button type="submit" className="btn btn-primary" disabled={!valid || !permission || !token || Boolean(working)}>
        {t(working ?? (board ? "render" : "draft"))}<Icon name="arrow" />
      </button>
      {working && <p role="status">{t(working)}</p>}
      {message && <p className="lecture-message" role="alert">{t(message)}</p>}
    </div>
  </form>;
}
