import { z } from "zod";

const text = (limit: number) => z.string().min(1).max(limit).regex(/\S/);
const label = text(64);
const extent = z.number().int().min(1).max(20);
const coordinate = z.number().min(-20).max(20);

export const StudyVisual = z.discriminatedUnion("type", [
  z.strictObject({ type: z.literal("axes"), xLabel: label, yLabel: label, xExtent: extent, yExtent: extent }),
  z.strictObject({
    type: z.literal("functionPlot"),
    xLabel: label,
    yLabel: label,
    xExtent: extent,
    yExtent: extent,
    family: z.enum(["linear", "quadratic", "sine", "cosine"]),
    scale: coordinate,
    shift: coordinate,
    offset: coordinate,
  }),
  z.strictObject({
    type: z.literal("equation"),
    expression: z.string().min(1).max(100).regex(/^[A-Za-z0-9 .,=+\-*/^()[\]<>×÷−±≈≤≥α-ωΑ-Ωπ∞√∑∫₀-₉²³]+$/u),
  }),
  z.strictObject({ type: z.literal("labelledBox"), label, body: text(200) }),
  z.strictObject({ type: z.literal("arrow"), source: label, destination: label, label }),
  z.strictObject({
    type: z.literal("numberLine"), origin: coordinate, step: z.number().min(0.25).max(10),
    ticks: z.number().int().min(3).max(9), label,
  }),
  z.strictObject({
    type: z.literal("barChart"),
    bars: z.array(z.strictObject({ label: text(24), value: z.number().min(0).max(10000) })).min(2).max(6),
    yLabel: label,
  }),
  z.strictObject({ type: z.literal("highlight"), before: z.string().max(72), term: label, after: z.string().max(72) }),
  z.strictObject({ type: z.literal("text"), text: text(200) }),
]);
export type StudyVisual = z.infer<typeof StudyVisual>;

export const Storyboard = z.strictObject({
  version: z.literal(1),
  aspect: z.literal("9:16"),
  locale: z.enum(["en", "zh-HK"]),
  title: text(100),
  scenes: z.array(z.strictObject({
    seconds: z.number().int().min(4).max(15),
    narration: text(280),
    visual: StudyVisual,
  })).min(1).max(6),
});
export type Storyboard = z.infer<typeof Storyboard>;
