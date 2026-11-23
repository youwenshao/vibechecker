const maxFileBytes = 24 * 1024 * 1024;
const maxText = 160_000;

export function glossaryTerms(value: string) {
  return [...new Set(value.split(/[\n,]+/).map((term) => term.trim().slice(0, 120)).filter(Boolean))].slice(0, 100);
}

function suggestTerms(text: string) {
  const counts = new Map<string, { word: string; weight: number }>();
  for (const match of text.slice(0, maxText).matchAll(/\b[A-Za-z][A-Za-z0-9-]{2,}\b/g)) {
    const word = match[0];
    const key = word.toLowerCase();
    const previous = counts.get(key);
    if (previous) previous.weight++;
    else if (word.length >= 7 || /^[A-Z][A-Z0-9]{2,}$/.test(word)) {
      counts.set(key, { word, weight: word === word.toUpperCase() ? 4 : 0 });
    }
  }
  return [...counts.values()].sort((a, b) => b.weight - a.weight).slice(0, 100).map(({ word }) => word);
}

async function pdfText(data: ArrayBuffer) {
  const { getDocument, GlobalWorkerOptions } = await import("pdfjs-dist");
  GlobalWorkerOptions.workerSrc = "/media-assets/pdf.worker.min.mjs";
  const task = getDocument({ data, enableXfa: false, useSystemFonts: false });
  try {
    const document = await task.promise;
    let text = "";
    for (let i = 1; i <= Math.min(document.numPages, 80) && text.length < maxText; i++) {
      const page = await document.getPage(i);
      const { items } = await page.getTextContent();
      text += items.map((item) => "str" in item ? item.str : "").join(" ") + "\n";
      page.cleanup();
    }
    return text;
  } finally {
    await task.destroy();
  }
}

async function slidesText(data: ArrayBuffer) {
  const { unzipSync, strFromU8 } = await import("fflate");
  let total = 0;
  const files = unzipSync(new Uint8Array(data), { filter: ({ name, originalSize }) => {
    if (!/^ppt\/slides\/slide\d+\.xml$/.test(name) || total + originalSize > 4 * 1024 * 1024) return false;
    total += originalSize;
    return true;
  } });
  const parser = new DOMParser();
  return Object.values(files).map((slide) => {
    const xml = parser.parseFromString(strFromU8(slide), "application/xml");
    return Array.from(xml.getElementsByTagNameNS(
      "http://schemas.openxmlformats.org/drawingml/2006/main", "t",
    ), (node) => node.textContent).join(" ");
  }).join("\n");
}

export async function extractGlossary(file: File) {
  if (file.size > maxFileBytes) throw Error("Glossary file too large");
  const extension = file.name.split(".").pop()?.toLowerCase();
  if (extension === "txt") {
    const text = (await file.text()).slice(0, maxText);
    const lines = text.trim().split(/[\n,]+/);
    return lines.every((line) => line.trim().split(/\s+/).length <= 5)
      ? glossaryTerms(text) : suggestTerms(text);
  }
  if (extension === "pdf") return suggestTerms(await pdfText(await file.arrayBuffer()));
  if (extension === "pptx") return suggestTerms(await slidesText(await file.arrayBuffer()));
  throw Error("Unsupported glossary file");
}
