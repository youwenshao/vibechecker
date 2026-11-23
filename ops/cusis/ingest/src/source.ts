import { createHash } from "node:crypto";
import { normalizeCatalog, type SubjectCatalog } from "@vibechecker/cusis-catalog";
import type { CatalogPin } from "./pin.ts";

const repository = "EagleZhen/another-cuhk-course-planner";
const gitSha = /^[0-9a-f]{40}$/;
const fileName = /^([A-Z][A-Z0-9_]{1,11})\.json$/;
const directoryName = /^(?:\d{4}-\d{2}|no-terms)$/;

type TreeEntry = { path: string; type: string; sha: string };
export type Snapshot = {
  sha: string;
  scrapedAt: string;
  sourceScrapes: Record<string, string>;
  catalogs: SubjectCatalog[];
  sourceFiles: number;
};

async function request(url: string, fetcher: typeof fetch) {
  const response = await fetcher(url, { redirect: "error", signal: AbortSignal.timeout(30_000) });
  if (!response.ok) throw new Error("Catalog request failed (" + response.status + ") for " + url);
  return response;
}

function timestamp(value: string) {
  const match = value
    .trim()
    .match(/^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})(?:\.(\d{1,6}))?(?:Z|\+00:00)$/);
  if (
    !match ||
    !Number.isFinite(Date.parse(value.trim())) ||
    new Date(value.trim()).toISOString().slice(0, 19) !== match[1]
  ) {
    throw new Error("Invalid upstream scrape timestamp");
  }
  return match[1] + "." + (match[2] ?? "").padEnd(6, "0") + "Z";
}

export async function fetchSnapshot(
  pin: CatalogPin,
  fetcher: typeof fetch = fetch,
): Promise<Snapshot> {
  if (!gitSha.test(pin.sha)) throw new Error("Catalog pin must be a full lowercase Git commit SHA");
  const directories = new Set(pin.sources.map((source) => source.directory));
  if (
    !directories.size ||
    directories.size !== pin.sources.length ||
    [...directories].some((value) => !directoryName.test(value))
  ) {
    throw new Error("Invalid catalog source directories");
  }
  const base = "https://raw.githubusercontent.com/" + repository + "/" + pin.sha + "/";
  const treeUrl =
    "https://api.github.com/repos/" + repository + "/git/trees/" + pin.sha + "?recursive=1";
  const manifest = (await (await request(treeUrl, fetcher)).json()) as {
    truncated?: boolean;
    tree?: TreeEntry[];
  };
  if (manifest.truncated !== false || !Array.isArray(manifest.tree))
    throw new Error("Incomplete catalog Git tree");
  const files = manifest.tree.filter((entry) => entry.type === "blob");

  async function read(entry: TreeEntry) {
    if (!gitSha.test(entry.sha)) throw new Error("Missing Git blob SHA for " + entry.path);
    const bytes = Buffer.from(await (await request(base + entry.path, fetcher)).arrayBuffer());
    const actual = createHash("sha1")
      .update("blob " + bytes.length + "\0")
      .update(bytes)
      .digest("hex");
    if (actual !== entry.sha) throw new Error("Git blob checksum differs for " + entry.path);
    return new TextDecoder("utf-8", { fatal: true }).decode(bytes);
  }

  const selected: { entry: TreeEntry; subject: string; directory: string }[] = [];
  const sourceScrapes: Record<string, string> = {};
  for (const { directory, exclude } of pin.sources) {
    const prefix = "data/" + directory + "/";
    const stamp = files.find((entry) => entry.path === prefix + "_scraped_at.txt");
    if (!stamp) throw new Error("Missing scrape timestamp for " + directory);
    sourceScrapes[directory] = timestamp(await read(stamp));
    const sources = files.flatMap((entry) => {
      const subject = entry.path.startsWith(prefix)
        ? entry.path.slice(prefix.length).match(fileName)?.[1]
        : undefined;
      return subject && !exclude?.includes(subject) ? [{ entry, subject, directory }] : [];
    });
    if (!sources.length) throw new Error("No subject catalogs for " + directory);
    selected.push(...sources);
  }

  const catalogs = new Array<SubjectCatalog>(selected.length);
  let next = 0;
  await Promise.all(
    Array.from({ length: 8 }, async () => {
      while (next < selected.length) {
        const index = next++;
        const { entry, subject, directory } = selected[index]!;
        try {
          const catalog = normalizeCatalog(JSON.parse(await read(entry)));
          if (catalog.subject !== subject) throw new Error("Subject differs from filename");
          if (
            catalog.courses.some((course) =>
              course.offerings.some((offering) => {
                const academicYear = offering.academicYear;
                return (
                  directory !==
                  academicYear + "-" + String((academicYear + 1) % 100).padStart(2, "0")
                );
              }),
            )
          ) {
            throw new Error("Offering differs from source academic year");
          }
          catalogs[index] = catalog;
        } catch (cause) {
          throw new Error("Invalid catalog file " + entry.path, { cause });
        }
      }
    }),
  );

  const codes = new Set<string>();
  for (const catalog of catalogs) {
    for (const course of catalog.courses) {
      if (codes.has(course.code)) throw new Error("Duplicate course " + course.code);
      codes.add(course.code);
      const terms = new Set<string>();
      for (const offering of course.offerings) {
        if (terms.has(offering.termCode))
          throw new Error("Duplicate offering " + course.code + " " + offering.termCode);
        terms.add(offering.termCode);
        if (
          offering.sections.length !==
          new Set(offering.sections.map((section) => section.classNumber)).size
        ) {
          throw new Error("Duplicate class number for " + course.code + " " + offering.termCode);
        }
      }
    }
  }
  if (!codes.size) throw new Error("The catalog snapshot contains no courses");
  const scrapedAt = Object.values(sourceScrapes).sort().at(-1)!;
  return { sha: pin.sha, scrapedAt, sourceScrapes, catalogs, sourceFiles: selected.length };
}
