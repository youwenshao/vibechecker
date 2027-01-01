export type ForgeScene = {
  id: string;
  headline: string;
  visual: string;
  captionTop: string;
  captionBottom: string;
  narration: string;
  durationSec: number;
};

export type TimedScene = ForgeScene & {
  startSec: number;
  endSec: number;
};

export function computeSceneTimeline(scenes: ForgeScene[]): {
  items: TimedScene[];
  totalSec: number;
} {
  let cursor = 0;
  const items = scenes.map((scene) => {
    const dur = Math.max(1, Math.round(scene.durationSec));
    const startSec = cursor;
    const endSec = cursor + dur;
    cursor = endSec;
    return { ...scene, durationSec: dur, startSec, endSec };
  });
  return { items, totalSec: cursor };
}

export function formatDuration(seconds: number): string {
  const safe = Math.max(0, Math.round(seconds));
  const m = Math.floor(safe / 60);
  const s = safe % 60;
  return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
}

export interface Canvas2DLike {
  fillStyle: string | CanvasGradient | CanvasPattern;
  strokeStyle: string | CanvasGradient | CanvasPattern;
  lineWidth: number;
  font: string;
  textAlign: CanvasTextAlign;
  textBaseline: CanvasTextBaseline;
  fillRect(x: number, y: number, w: number, h: number): void;
  strokeRect(x: number, y: number, w: number, h: number): void;
  fillText(text: string, x: number, y: number, maxWidth?: number): void;
}

export function renderStoryboardFrame(
  ctx: Canvas2DLike,
  opts: {
    width: number;
    height: number;
    scene: ForgeScene;
    sceneNumber: number;
    sceneCount: number;
    courseCode: string;
    presetLabel: string;
    progress: number;
  },
) {
  const { width, height, scene, sceneNumber, sceneCount, courseCode, presetLabel, progress } = opts;

  // Obsidian studio canvas background
  ctx.fillStyle = "#111110";
  ctx.fillRect(0, 0, width, height);

  // Subtle divider between top Manim equation zone and bottom caption zone
  ctx.fillStyle = "#191917";
  ctx.fillRect(0, Math.floor(height * 0.54), width, Math.ceil(height * 0.46));

  ctx.strokeStyle = "#33312b";
  ctx.lineWidth = 2;
  ctx.strokeRect(18, 18, width - 36, height - 36);

  // Header metadata
  ctx.fillStyle = "#d8ff3e";
  ctx.font = "600 18px monospace";
  ctx.textAlign = "left";
  ctx.textBaseline = "top";
  ctx.fillText(`${(courseCode || "STUDY").toUpperCase()} · SCENE ${sceneNumber}/${sceneCount}`, 36, 40, width - 72);

  ctx.fillStyle = "#c8c2b6";
  ctx.font = "500 14px monospace";
  ctx.fillText(presetLabel.toUpperCase(), 36, 68, width - 72);

  // Headline
  ctx.fillStyle = "#faf8f4";
  ctx.font = "600 24px sans-serif";
  ctx.fillText(scene.headline, 36, 118, width - 72);

  // Equation / visual centerpiece in top half
  ctx.fillStyle = "#d8ff3e";
  ctx.font = "600 32px monospace";
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  ctx.fillText(scene.visual, width / 2, height * 0.34, width - 84);

  // Chartreuse high-contrast karaoke caption blocks
  const drawPill = (label: string, y: number) => {
    ctx.fillStyle = "#d8ff3e";
    ctx.fillRect(42, y, width - 84, 52);
    ctx.fillStyle = "#171512";
    ctx.font = "700 22px sans-serif";
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText(label.toUpperCase(), width / 2, y + 26, width - 104);
  };

  drawPill(scene.captionTop, Math.floor(height * 0.62));
  drawPill(scene.captionBottom, Math.floor(height * 0.7));

  // Progress bar
  const barY = height - 88;
  ctx.fillStyle = "#33312b";
  ctx.fillRect(36, barY, width - 72, 6);
  ctx.fillStyle = "#d8ff3e";
  ctx.fillRect(36, barY, Math.max(8, Math.round((width - 72) * Math.max(0, Math.min(1, progress)))), 6);

  // Transparent disclosure footer
  ctx.fillStyle = "#c8c2b6";
  ctx.font = "500 13px monospace";
  ctx.textAlign = "center";
  ctx.textBaseline = "bottom";
  ctx.fillText("AI-assisted study clip · vibechecker.io", width / 2, height - 34, width - 72);
}

export async function exportStoryboardWebm({
  scenes,
  courseCode,
  presetLabel,
  onProgress,
}: {
  scenes: ForgeScene[];
  courseCode: string;
  presetLabel: string;
  onProgress?: (pct: number) => void;
}): Promise<{ blob: Blob; filename: string }> {
  if (typeof window === "undefined" || typeof MediaRecorder === "undefined") {
    throw new Error("unsupported");
  }
  const canvas = document.createElement("canvas");
  canvas.width = 540;
  canvas.height = 960;
  if (typeof canvas.captureStream !== "function") {
    throw new Error("unsupported");
  }
  const ctx = canvas.getContext("2d");
  if (!ctx) throw new Error("unsupported");

  const mimeType = MediaRecorder.isTypeSupported("video/webm;codecs=vp9")
    ? "video/webm;codecs=vp9"
    : MediaRecorder.isTypeSupported("video/webm")
      ? "video/webm"
      : "";
  if (!mimeType) throw new Error("unsupported");

  const stream = canvas.captureStream(24);
  const recorder = new MediaRecorder(stream, { mimeType, videoBitsPerSecond: 1_200_000 });
  const chunks: BlobPart[] = [];
  recorder.ondataavailable = (ev) => {
    if (ev.data && ev.data.size > 0) chunks.push(ev.data);
  };

  // Cap per-scene export duration so browser-native clip export finishes briskly
  const previewMsPerScene = 1800;
  const totalMs = Math.max(1800, scenes.length * previewMsPerScene);

  return new Promise((resolve, reject) => {
    recorder.onerror = () => reject(new Error("render_failed"));
    recorder.onstop = () => {
      const blob = new Blob(chunks, { type: "video/webm" });
      const safeName = (courseCode || "study").toLowerCase().replace(/[^a-z0-9_-]/g, "-");
      resolve({ blob, filename: `${safeName}-9x16.webm` });
    };

    const startedAt = performance.now();
    recorder.start(120);

    function step() {
      const elapsed = performance.now() - startedAt;
      const ratio = Math.min(1, elapsed / totalMs);
      const sceneIndex = Math.min(scenes.length - 1, Math.floor(elapsed / previewMsPerScene));
      renderStoryboardFrame(ctx!, {
        width: canvas.width,
        height: canvas.height,
        scene: scenes[sceneIndex],
        sceneNumber: sceneIndex + 1,
        sceneCount: scenes.length,
        courseCode,
        presetLabel,
        progress: ratio,
      });
      onProgress?.(Math.min(99, Math.round(ratio * 100)));
      if (elapsed < totalMs) {
        window.setTimeout(step, 80);
      } else {
        onProgress?.(100);
        recorder.stop();
      }
    }

    step();
  });
}
