"use client";
import { useEffect, useId, useRef, useState } from "react";
import { useLocale, useTranslations } from "next-intl";
import type { LectureStudioData } from "../lib/server/llm";
import { computeSceneTimeline, exportStoryboardWebm, formatDuration } from "../lib/video-forge";
import { DemandCard } from "./DemandCard";
import { Icon } from "./Icons";

function downloadBlob(filename: string, content: string | Blob, mime: string) {
  const blob = content instanceof Blob ? content : new Blob([content], { type: mime });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}

function srtTime(sec: number): string {
  const h = String(Math.floor(sec / 3600)).padStart(2, "0");
  const m = String(Math.floor((sec % 3600) / 60)).padStart(2, "0");
  const s = String(sec % 60).padStart(2, "0");
  return `${h}:${m}:${s},000`;
}

export function LecturePreview() {
  const t = useTranslations("lecture");
  const locale = useLocale() as "en" | "zh-HK";
  const id = useId();
  const fileRef = useRef<HTMLInputElement>(null);
  const audioInputRef = useRef<HTMLInputElement>(null);

  const [gear, setGear] = useState<"notes" | "brainrot">("notes");
  const [preset, setPreset] = useState<"preset1" | "preset2" | "preset3">("preset1");

  const [courseCode, setCourseCode] = useState("CSCI3100");
  const [glossaryInput, setGlossaryInput] = useState("amortized analysis, potential function, dynamic array");
  const [transcript, setTranscript] = useState(() => t("sampleTranscript"));
  const [audioMeta, setAudioMeta] = useState<{
    name: string;
    mb: string;
    duration: string;
    opusMb: string;
  } | null>(null);

  const [enabled, setEnabled] = useState(true);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<"disabled" | "unconfigured" | "quota" | "unavailable" | "tooShort" | null>(null);

  const [studio, setStudio] = useState<LectureStudioData>(() => ({
    title: t("notesTitle"),
    summary: t("notesBody"),
    takeaways: [t("def1"), t("def2")],
    glossary: [
      { term: t("term1"), zhTerm: "攤還成本", definition: t("def1") },
      { term: t("term2"), zhTerm: "勢能法", definition: t("def2") },
    ],
    storyboard: [
      {
        id: "s1",
        headline: "Doubling Analysis",
        visual: "T(n) = n + ∑ 2^k ≤ 3n → O(1)",
        captionTop: t("caption1"),
        captionBottom: t("caption2"),
        narration: t("notesBody"),
        durationSec: 10,
      },
      {
        id: "s2",
        headline: "Potential Function",
        visual: "Φ(D_i) = 2 · size_i − cap_i ≥ 0",
        captionTop: "POTENTIAL BANK Φ",
        captionBottom: "PREPAYS NEXT RESIZE",
        narration: t("def2"),
        durationSec: 10,
      },
    ],
    model: "seed",
  }));

  const [sceneIdx, setSceneIdx] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [speaking, setSpeaking] = useState(false);
  const [exportPct, setExportPct] = useState<number | null>(null);
  const [exportErr, setExportErr] = useState<string | null>(null);

  useEffect(() => {
    let mounted = true;
    fetch("/api/quota", { cache: "no-store" })
      .then((r) => (r.ok ? r.json() : null))
      .then((q) => {
        if (mounted && q?.flags && q.flags.lecture_preview_enabled === false) {
          setEnabled(false);
        }
      })
      .catch(() => {});
    return () => {
      mounted = false;
    };
  }, []);

  useEffect(() => {
    return () => {
      if (typeof window !== "undefined" && "speechSynthesis" in window) {
        window.speechSynthesis.cancel();
      }
    };
  }, []);

  useEffect(() => {
    if (!playing || gear !== "brainrot") return;
    if (typeof window !== "undefined" && window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      setPlaying(false);
      return;
    }
    const timer = window.setInterval(() => {
      setSceneIdx((prev) => (prev + 1) % studio.storyboard.length);
    }, preset === "preset3" ? 2200 : 3400);
    return () => window.clearInterval(timer);
  }, [playing, gear, preset, studio.storyboard.length]);

  async function importFile(file?: File) {
    if (!file) return;
    const raw = await file.text();
    const cleaned = raw.replace(/^\d+\r?\n\d{2}:\d{2}:[^\n]+\r?\n/gm, "").slice(0, 12000);
    setTranscript(cleaned);
    setError(null);
    if (fileRef.current) fileRef.current.value = "";
  }

  function inspectAudioFile(file?: File) {
    if (!file) return;
    const mb = (file.size / (1024 * 1024)).toFixed(2);
    const url = URL.createObjectURL(file);
    const audio = document.createElement("audio");
    audio.preload = "metadata";
    audio.onloadedmetadata = () => {
      const sec = Number.isFinite(audio.duration) ? audio.duration : 0;
      const opusMb = sec > 0 ? ((sec * 24_000) / 8 / (1024 * 1024)).toFixed(2) : mb;
      setAudioMeta({
        name: file.name,
        mb,
        duration: formatDuration(sec),
        opusMb,
      });
      URL.revokeObjectURL(url);
    };
    audio.onerror = () => {
      setAudioMeta({
        name: file.name,
        mb,
        duration: "00:00",
        opusMb: mb,
      });
      URL.revokeObjectURL(url);
    };
    audio.src = url;
    if (audioInputRef.current) audioInputRef.current.value = "";
  }

  async function generateStudio() {
    if (!enabled) {
      setError("disabled");
      return;
    }
    const trimmed = transcript.trim();
    if (trimmed.length < 40) {
      setError("tooShort");
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const glossaryTerms = glossaryInput
        .split(/[,，\n]/)
        .map((s) => s.trim())
        .filter(Boolean)
        .slice(0, 20);
      const res = await fetch("/api/lecture-studio", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({
          courseCode: courseCode.trim().slice(0, 32),
          transcript: trimmed,
          glossaryTerms,
          locale,
        }),
      });
      if (!res.ok) {
        const body = await res.json().catch(() => ({}));
        const code = body?.code;
        if (code === "disabled" || code === "unconfigured" || code === "quota") {
          setError(code);
        } else {
          setError("unavailable");
        }
        return;
      }
      const data = (await res.json()) as LectureStudioData;
      setStudio(data);
      setSceneIdx(0);
    } catch {
      setError("unavailable");
    } finally {
      setLoading(false);
    }
  }

  function updateActiveScene(patch: Partial<LectureStudioData["storyboard"][number]>) {
    setStudio((prev) => ({
      ...prev,
      storyboard: prev.storyboard.map((sc, idx) => (idx === sceneIdx ? { ...sc, ...patch } : sc)),
    }));
  }

  function toggleSpeak() {
    if (typeof window === "undefined" || !("speechSynthesis" in window)) return;
    if (speaking) {
      window.speechSynthesis.cancel();
      setSpeaking(false);
      return;
    }
    const active = studio.storyboard[sceneIdx];
    if (!active) return;
    window.speechSynthesis.cancel();
    const utter = new SpeechSynthesisUtterance(active.narration);
    utter.rate = preset === "preset1" ? 1.25 : preset === "preset3" ? 1.35 : 1.0;
    utter.onend = () => setSpeaking(false);
    utter.onerror = () => setSpeaking(false);
    setSpeaking(true);
    window.speechSynthesis.speak(utter);
  }

  async function renderWebm() {
    setExportErr(null);
    setExportPct(0);
    try {
      const { blob, filename } = await exportStoryboardWebm({
        scenes: studio.storyboard,
        courseCode,
        presetLabel: t(preset),
        onProgress: setExportPct,
      });
      downloadBlob(filename, blob, "video/webm");
    } catch {
      setExportErr(t("exportWebmUnsupported"));
    } finally {
      setExportPct(null);
    }
  }

  function exportMarkdown() {
    const md = [
      `# ${studio.title}`,
      "",
      studio.summary,
      "",
      `## ${t("takeawaysTitle")}`,
      ...studio.takeaways.map((item) => `- ${item}`),
      "",
      `## ${t("glossaryTitle")}`,
      ...studio.glossary.map((g) => `- **${g.term}** (${g.zhTerm}): ${g.definition}`),
    ].join("\n");
    downloadBlob(`${(courseCode || "lecture").toLowerCase()}-notes.md`, md, "text/markdown;charset=utf-8");
  }

  function exportSrt() {
    const timeline = computeSceneTimeline(studio.storyboard);
    const blocks = timeline.items.map(
      (sc, idx) =>
        `${idx + 1}\n${srtTime(sc.startSec)} --> ${srtTime(sc.endSec)}\n${sc.captionTop}\n${sc.captionBottom}\n`,
    );
    downloadBlob(`${(courseCode || "lecture").toLowerCase()}-captions.srt`, blocks.join("\n"), "text/plain;charset=utf-8");
  }

  const activeScene = studio.storyboard[sceneIdx] ?? studio.storyboard[0];
  const timeline = computeSceneTimeline(studio.storyboard);

  return (
    <div>
      <header className="studio-hero">
        <div>
          <span className="studio-badge">{t("badge")}</span>
          <h1>{t("title")}</h1>
          <p>{t("intro")}</p>
        </div>
        <div className="gear-switch" role="group" aria-label={t("badge")}>
          <button
            type="button"
            aria-pressed={gear === "notes"}
            onClick={() => setGear("notes")}
          >
            {t("gearNotes")}
          </button>
          <button
            type="button"
            aria-pressed={gear === "brainrot"}
            onClick={() => setGear("brainrot")}
          >
            {t("gearBrainrot")}
          </button>
        </div>
      </header>

      {gear === "notes" ? (
        <div className="lecture-stack">
          <section className="lecture-composer plate" aria-label={t("transcriptLabel")}>
            <div className="composer-meta">
              <label className="composer-field">
                <span>{t("courseLabel")}</span>
                <input
                  type="text"
                  maxLength={32}
                  value={courseCode}
                  placeholder={t("coursePlaceholder")}
                  onChange={(e) => setCourseCode(e.target.value)}
                />
              </label>
              <label className="composer-field composer-wide">
                <span>{t("glossaryInputLabel")}</span>
                <input
                  type="text"
                  maxLength={240}
                  value={glossaryInput}
                  placeholder={t("glossaryPlaceholder")}
                  onChange={(e) => setGlossaryInput(e.target.value)}
                />
              </label>
            </div>

            <div className="composer-text">
              <div className="composer-head">
                <label htmlFor={id + "-transcript"}>{t("transcriptLabel")}</label>
                <div className="composer-tools">
                  <button
                    type="button"
                    className="btn btn-quiet"
                    onClick={() => {
                      setTranscript(t("sampleTranscript"));
                      setError(null);
                    }}
                  >
                    <Icon name="pen" />
                    {t("loadSample")}
                  </button>
                  <input
                    ref={fileRef}
                    type="file"
                    accept=".txt,.md,.srt,.vtt"
                    className="file-input"
                    tabIndex={-1}
                    aria-label={t("uploadHelp")}
                    onChange={(e) => void importFile(e.target.files?.[0])}
                  />
                  <button
                    type="button"
                    className="btn btn-quiet"
                    onClick={() => fileRef.current?.click()}
                  >
                    <Icon name="attach" />
                    {t("uploadNotes")}
                  </button>
                </div>
              </div>
              <textarea
                id={id + "-transcript"}
                value={transcript}
                disabled={loading}
                maxLength={12000}
                placeholder={t("transcriptPlaceholder")}
                onChange={(e) => {
                  setTranscript(e.target.value);
                  setError(null);
                }}
                dir="auto"
              />
            </div>

            <div className="composer-actions">
              <button
                type="button"
                className="btn btn-primary"
                disabled={loading || !enabled}
                onClick={() => void generateStudio()}
              >
                <Icon name="sliders" />
                {t(loading ? "generatingButton" : "generateButton")}
              </button>
              <p className="coach-privacy">
                <Icon name="lock" />
                <span>{t("privacyNote")}</span>
              </p>
            </div>

            {!enabled && <p className="status" role="status">{t("disabled")}</p>}
            {error && <p className="notice" role="alert">{t(error)}</p>}

            <div className="audio-stub">
              <div className="audio-stub-head">
                <div>
                  <strong>{t("audioStubTitle")}</strong>
                  <p>{t("audioStubBody")}</p>
                </div>
                <div>
                  <input
                    ref={audioInputRef}
                    type="file"
                    accept="audio/*,.mp3,.m4a,.wav,.ogg,.webm"
                    className="file-input"
                    tabIndex={-1}
                    aria-label={t("audioInspectHelp")}
                    onChange={(e) => inspectAudioFile(e.target.files?.[0])}
                  />
                  <button
                    type="button"
                    className="btn btn-quiet"
                    onClick={() => audioInputRef.current?.click()}
                  >
                    <Icon name="attach" />
                    {t("audioInspectBtn")}
                  </button>
                </div>
              </div>
              {audioMeta && <p className="audio-meta" role="status">{t("audioMetaSummary", audioMeta)}</p>}
            </div>
          </section>

          <div className="lecture-notes">
            <article className="notes-sheet">
              <div className="notes-head">
                <h2>{studio.title}</h2>
                {studio.model !== "seed" && <span className="coach-model">{t("modelTag", { model: studio.model })}</span>}
              </div>
              <p>{studio.summary}</p>
              <h3>{t("takeawaysTitle")}</h3>
              <ul className="takeaway-list">
                {studio.takeaways.map((item, idx) => (
                  <li key={idx}>{item}</li>
                ))}
              </ul>
              <div className="notes-exports">
                <button type="button" className="btn" onClick={exportMarkdown}>
                  <Icon name="download" />
                  {t("exportMarkdown")}
                </button>
                <button type="button" className="btn btn-quiet" onClick={exportSrt}>
                  <Icon name="download" />
                  {t("exportSrt")}
                </button>
              </div>
            </article>

            <aside className="glossary-list" aria-label={t("glossaryTitle")}>
              <h2>{t("glossaryTitle")}</h2>
              <dl>
                {studio.glossary.map((entry, idx) => (
                  <div key={idx}>
                    <dt>
                      {entry.term} · {entry.zhTerm}
                    </dt>
                    <dd>{entry.definition}</dd>
                  </div>
                ))}
              </dl>
            </aside>
          </div>
        </div>
      ) : (
        <section className="brainrot-stage" aria-label={t("stageTitle")}>
          <div className="brainrot-controls">
            <div className="brainrot-head-row">
              <h2>{t("stageTitle")}</h2>
              <span className="forge-duration">{formatDuration(timeline.totalSec)}</span>
            </div>
            <p>{t("stageBody")}</p>

            <div className="preset-grid" role="group" aria-label={t("stageTitle")}>
              {(["preset1", "preset2", "preset3"] as const).map((key) => (
                <button
                  key={key}
                  type="button"
                  className="preset-btn"
                  aria-pressed={preset === key}
                  onClick={() => setPreset(key)}
                >
                  {t(key)}
                </button>
              ))}
            </div>

            <div className="scene-strip" role="group" aria-label={t("sceneLabel", { n: sceneIdx + 1 })}>
              {studio.storyboard.map((sc, idx) => (
                <button
                  key={sc.id}
                  type="button"
                  className="preset-btn"
                  aria-pressed={sceneIdx === idx}
                  onClick={() => {
                    setSceneIdx(idx);
                    setPlaying(false);
                  }}
                >
                  {t("sceneLabel", { n: idx + 1 })}: {sc.headline}
                </button>
              ))}
              <button
                type="button"
                className="preset-btn"
                aria-pressed={playing}
                onClick={() => setPlaying((p) => !p)}
              >
                {t(playing ? "pausePreview" : "playPreview")}
              </button>
            </div>

            {activeScene && (
              <div className="scene-editor">
                <h3>{t("editSceneHeading")}</h3>
                <div className="scene-edit-grid">
                  <label>
                    <span>{t("editVisualLabel")}</span>
                    <input
                      type="text"
                      maxLength={140}
                      value={activeScene.visual}
                      onChange={(e) => updateActiveScene({ visual: e.target.value })}
                    />
                  </label>
                  <label>
                    <span>{t("editCaptionTopLabel")}</span>
                    <input
                      type="text"
                      maxLength={70}
                      value={activeScene.captionTop}
                      onChange={(e) => updateActiveScene({ captionTop: e.target.value })}
                    />
                  </label>
                  <label>
                    <span>{t("editCaptionBottomLabel")}</span>
                    <input
                      type="text"
                      maxLength={70}
                      value={activeScene.captionBottom}
                      onChange={(e) => updateActiveScene({ captionBottom: e.target.value })}
                    />
                  </label>
                </div>
                <label className="scene-narration-edit">
                  <span>{t("narrationLabel", { sec: activeScene.durationSec })}</span>
                  <textarea
                    maxLength={360}
                    value={activeScene.narration}
                    onChange={(e) => updateActiveScene({ narration: e.target.value })}
                  />
                </label>
              </div>
            )}

            <div className="forge-actions">
              <button
                type="button"
                className="btn btn-primary"
                disabled={exportPct !== null}
                onClick={() => void renderWebm()}
              >
                <Icon name="download" />
                {exportPct !== null ? t("exportingWebm", { pct: exportPct }) : t("exportWebm")}
              </button>
              <button type="button" className="preset-btn" onClick={toggleSpeak}>
                {t(speaking ? "stopNarration" : "speakNarration")}
              </button>
            </div>

            {exportErr && <p className="render-stub-note" role="alert">{exportErr}</p>}
            <p className="render-stub-note">
              <strong>{t("renderStubButton")}</strong> — {t("renderStubHint")}
            </p>
          </div>

          <div className="phone-frame" aria-label={t("stageTitle")}>
            <div className="phone-top">
              <strong>{activeScene?.visual ?? "T(n) = O(n) -> O(1)"}</strong>
            </div>
            <div className="phone-bottom">
              <span className="caption-pill">{activeScene?.captionTop ?? t("caption1")}</span>
              <span className="caption-pill">{activeScene?.captionBottom ?? t("caption2")}</span>
            </div>
          </div>
        </section>
      )}

      <div className="invite-grid" style={{ marginTop: 28 }}>
        <DemandCard
          compact
          featureKey="lecture_notes"
          title={t("demandNotesLabel")}
          body={t("demandBody")}
        />
        <DemandCard
          compact
          featureKey="brainrot_video"
          title={t("demandVideoLabel")}
          body={t("demandBody")}
        />
      </div>
    </div>
  );
}
