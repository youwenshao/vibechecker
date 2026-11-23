import type { Transcript } from "@vibechecker/contracts/transcription";

export type ExportFormat = "pdf" | "docx" | "md" | "srt" | "zh-srt";
export type ExportOptions = {
  title: string;
  locale: string;
  summary: string;
  notes: string;
  original: string;
  translated: string;
};
export type Section = { heading: string; items: { time?: string; text: string }[]; bullets?: boolean };

export function timecode(milliseconds: number) {
  const seconds = Math.floor(milliseconds / 1000);
  return [Math.floor(seconds / 3600), Math.floor(seconds / 60) % 60, seconds % 60]
    .map((part) => String(part).padStart(2, "0")).join(":");
}

const srtTime = (time: number) => timecode(time) + "," + String(time % 1000).padStart(3, "0");

export function subtitles(rows: Transcript["paragraphs"]) {
  return rows.filter(({ startMs, endMs }) => endMs > startMs)
    .map(({ startMs, endMs, text }, index) =>
      (index + 1) + "\n" + srtTime(startMs) + " --> " + srtTime(endMs) + "\n" + text.replace(/\s+/g, " ").trim(),
    ).join("\n\n") + "\n";
}

function sections(transcript: Transcript, options: ExportOptions): Section[] {
  const timed = ({ startMs, text }: Transcript["paragraphs"][number]) => ({ time: timecode(startMs), text });
  const result: Section[] = [];
  if (transcript.summary) result.push({ heading: options.summary, items: [{ text: transcript.summary }] });
  if (transcript.notes?.length) result.push({
    heading: options.notes, bullets: true, items: transcript.notes.map((text) => ({ text })),
  });
  result.push({ heading: options.original, items: transcript.paragraphs.map(timed) });
  if (transcript.zhHK?.length) result.push({ heading: options.translated, items: transcript.zhHK.map(timed) });
  return result;
}

function markdown(title: string, blocks: Section[]) {
  return "# " + title + "\n\n" + blocks.map(({ heading, bullets, items }) => {
    const paragraphs = items.map(({ time, text }) => {
      if (time) return "**" + time + "**  \n" + text;
      return bullets ? "- " + text.replace(/\r?\n/g, "\n  ") : text;
    });
    return "## " + heading + "\n\n" + paragraphs.join(bullets ? "\n" : "\n\n");
  }).join("\n\n") + "\n";
}

async function wordDocument(title: string, blocks: Section[]) {
  const { Document, HeadingLevel, Packer, Paragraph, TextRun } = await import("docx");
  return Packer.toBlob(new Document({ title, sections: [{ children: [
    new Paragraph({ text: title, heading: HeadingLevel.TITLE }),
    ...blocks.flatMap(({ heading, items, bullets }) => [
      new Paragraph({ text: heading, heading: HeadingLevel.HEADING_1 }),
      ...items.map(({ text, time }) => new Paragraph({
        ...(bullets ? { bullet: { level: 0 } } : {}),
        children: [
          ...(time ? [new TextRun({ text: time + "  ", bold: true })] : []),
          ...text.split(/\r?\n/).map((line, index) => new TextRun({ text: line, break: index ? 1 : 0 })),
        ],
      })),
    ]),
  ] }] }));
}

export async function exportLecture(transcript: Transcript, options: ExportOptions, format: ExportFormat) {
  if (format === "srt" || format === "zh-srt") {
    const rows = format === "srt" ? transcript.paragraphs : transcript.zhHK ?? [];
    return new Blob([subtitles(rows)], { type: "application/x-subrip;charset=utf-8" });
  }
  const blocks = sections(transcript, options);
  if (format === "md") return new Blob([markdown(options.title, blocks)], { type: "text/markdown;charset=utf-8" });
  if (format === "docx") return wordDocument(options.title, blocks);
  const { lecturePdf } = await import("./LecturePdf");
  return lecturePdf(options, blocks);
}
