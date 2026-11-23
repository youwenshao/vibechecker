import { createHash } from "node:crypto";
import { expect, it, vi } from "vitest";
import { fetchSnapshot } from "./source.ts";

const sha = "a".repeat(40);
const pin = { sha, sources: [{ directory: "2026-27" }] };
function upstream(version = 3, corrupt = false) {
  const path = "data/2026-27/CSCI.json";
  const stamp = "data/2026-27/_scraped_at.txt";
  const blobs = new Map([
    [
      path,
      JSON.stringify({
        metadata: {
          schema_version: version,
          subject: "CSCI",
          subject_title: "Computer Science",
          total_courses: 1,
        },
        courses: [
          { subject: "CSCI", course_code: "1000", title: "Example", credits: "3.00", terms: [] },
        ],
      }),
    ],
    [stamp, "2026-11-22T14:22:06.843105+00:00\n"],
  ]);
  const tree = [...blobs].map(([path, text]) => ({
    path,
    type: "blob",
    sha: createHash("sha1")
      .update("blob " + Buffer.byteLength(text) + "\0")
      .update(text)
      .digest("hex"),
  }));
  return vi.fn<typeof fetch>(async (input) => {
    const url = String(input);
    if (url.startsWith("https://api.github.com/")) return Response.json({ truncated: false, tree });
    const key = url.split(sha + "/")[1]!;
    const text = blobs.get(key);
    if (!text) return new Response(null, { status: 404 });
    return new Response(text + (corrupt && key === path ? " " : ""));
  });
}

it("fetches every source and timestamp by commit and verifies the Git blob hashes", async () => {
  const fetcher = upstream();
  await expect(fetchSnapshot(pin, fetcher)).resolves.toMatchObject({
    sha,
    scrapedAt: "2026-11-22T14:22:06.843105Z",
    sourceScrapes: { "2026-27": "2026-11-22T14:22:06.843105Z" },
    sourceFiles: 1,
    catalogs: [{ courses: [{ code: "CSCI1000", units: { min: 3, max: 3 } }] }],
  });
  expect(fetcher.mock.calls.map(([url]) => String(url))).toEqual([
    "https://api.github.com/repos/EagleZhen/another-cuhk-course-planner/git/trees/" +
      sha +
      "?recursive=1",
    "https://raw.githubusercontent.com/EagleZhen/another-cuhk-course-planner/" +
      sha +
      "/data/2026-27/_scraped_at.txt",
    "https://raw.githubusercontent.com/EagleZhen/another-cuhk-course-planner/" +
      sha +
      "/data/2026-27/CSCI.json",
  ]);
});

it("fails closed for mutable refs, corrupt content and unsupported versions", async () => {
  const fetcher = upstream();
  await expect(fetchSnapshot({ ...pin, sha: "main" }, fetcher)).rejects.toThrow(/full lowercase/);
  expect(fetcher).not.toHaveBeenCalled();
  await expect(fetchSnapshot(pin, upstream(3, true))).rejects.toMatchObject({
    cause: { message: expect.stringContaining("checksum differs") },
  });
  await expect(fetchSnapshot(pin, upstream(1))).rejects.toMatchObject({
    cause: {
      issues: expect.arrayContaining([
        expect.objectContaining({ path: ["metadata", "schema_version"] }),
      ]),
    },
  });
});
