import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import { copyFile, mkdir, readFile, writeFile } from "node:fs/promises";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const target = fileURLToPath(new URL("../public/media-assets/", import.meta.url));
const packageFile = (specifier) => fileURLToPath(import.meta.resolve(specifier));
const wrapper = dirname(packageFile("@ffmpeg/ffmpeg/worker"));
await mkdir(target, { recursive: true });
await Promise.all([
  ...["index.js", "classes.js", "types.js", "utils.js", "worker.js", "const.js", "errors.js"]
    .map((file) => copyFile(join(wrapper, file), join(target, file))),
  copyFile(packageFile("@ffmpeg/core"), join(target, "ffmpeg-core.js")),
  copyFile(packageFile("@ffmpeg/core/wasm"), join(target, "ffmpeg-core.wasm")),
  copyFile(packageFile("pdfjs-dist/build/pdf.worker.min.mjs"), join(target, "pdf.worker.min.mjs")),
  copyFile(packageFile("pdfjs-dist/LICENSE"), join(target, "pdfjs-license.txt")),
]);

const notoBase = "https://raw.githubusercontent.com/notofonts/noto-cjk/Sans2.004/";
const notoFiles = [
  ["noto-hk.otf", "Sans/OTF/TraditionalChineseHK/NotoSansCJKhk-Regular.otf",
    "97c937514d645eae90415d30ba025e08a94d5bdffdc627404864f90aa0c7d83b"],
  ["noto-license.txt", "LICENSE", "6a73f9541c2de74158c0e7cf6b0a58ef774f5a780bf191f2d7ec9cc53efe2bf2"],
];
await Promise.all(notoFiles.map(async ([file, path, digest]) => {
  const local = join(target, file);
  const matches = (data) => createHash("sha256").update(data).digest("hex") === digest;
  if (await readFile(local).then(matches, () => false)) return;
  const bytes = execFileSync("curl", ["--fail", "--silent", "--show-error", "--retry", "2", "--max-time", "45", notoBase + path], {
    maxBuffer: 24 * 1024 * 1024,
  });
  if (!matches(bytes)) throw Error("Unexpected digest for " + file);
  await writeFile(local, bytes);
}));
