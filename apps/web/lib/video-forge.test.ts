import { describe, expect, it, vi } from "vitest";
import { computeSceneTimeline, formatDuration, renderStoryboardFrame, type ForgeScene } from "./video-forge";

const sampleScenes: ForgeScene[] = [
  {
    id: "s1",
    headline: "Doubling Bound",
    visual: "T(n) <= 3n -> O(1)",
    captionTop: "BOUNDED COPIES",
    captionBottom: "AVERAGE TO CONSTANT",
    narration: "Dynamic arrays copy n elements once per power of two.",
    durationSec: 10,
  },
  {
    id: "s2",
    headline: "Potential Method",
    visual: "Phi(D_i) = 2s - c",
    captionTop: "PREPAID TOKENS",
    captionBottom: "COVER NEXT RESIZE",
    narration: "Potential deposits pay for table reallocation.",
    durationSec: 15,
  },
];

describe("browser 9:16 Video Forge helpers", () => {
  it("computes cumulative scene timeline and formats MM:SS cleanly", () => {
    const timeline = computeSceneTimeline(sampleScenes);
    expect(timeline.totalSec).toBe(25);
    expect(timeline.items[0]).toMatchObject({ startSec: 0, endSec: 10 });
    expect(timeline.items[1]).toMatchObject({ startSec: 10, endSec: 25 });
    expect(formatDuration(75)).toBe("01:15");
    expect(formatDuration(0)).toBe("00:00");
  });

  it("renders Obsidian + Chartreuse storyboard frame with AI disclosure text", () => {
    const fillText = vi.fn();
    const fillRect = vi.fn();
    const strokeRect = vi.fn();
    renderStoryboardFrame(
      {
        fillStyle: "",
        strokeStyle: "",
        lineWidth: 1,
        font: "",
        textAlign: "left",
        textBaseline: "top",
        fillRect,
        strokeRect,
        fillText,
      },
      {
        width: 540,
        height: 960,
        scene: sampleScenes[0],
        sceneNumber: 1,
        sceneCount: 2,
        courseCode: "CSCI3100",
        presetLabel: "Subway Thesis",
        progress: 0.5,
      },
    );

    const renderedText = fillText.mock.calls.map((c) => String(c[0]));
    expect(renderedText).toContain("CSCI3100 · SCENE 1/2");
    expect(renderedText).toContain("T(n) <= 3n -> O(1)");
    expect(renderedText).toContain("BOUNDED COPIES");
    expect(renderedText).toContain("AI-assisted study clip · vibechecker.io");
    expect(fillRect).toHaveBeenCalled();
  });
});
