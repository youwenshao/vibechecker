const maxSeconds = 3 * 60 * 60;
const maxOutputBytes = 50 * 1024 * 1024;
const sampleRate = 16000;
const bitrate = 24000;

export class AudioLimitError extends Error {}
export type EncodedAudio = { blob: Blob; durationMs: number };

function durationMs(seconds: number) {
  // Opus Ogg granule positions use a 48 kHz time base.
  if (seconds > maxSeconds + 1 / 48000) throw new AudioLimitError();
  if (!Number.isFinite(seconds) || seconds <= 0) throw Error("Unreadable duration");
  return Math.min(maxSeconds * 1000, Math.ceil(seconds * 1000));
}

function opusDuration(buffer: ArrayBuffer) {
  const data = new DataView(buffer);
  if (data.byteLength > maxOutputBytes) throw new AudioLimitError();
  let offset = 0;
  let preSkip = 0;
  while (offset + 27 <= data.byteLength) {
    if (data.getUint32(offset) !== 0x4f676753) throw Error("Invalid Ogg page");
    const segments = data.getUint8(offset + 26);
    const header = offset + 27 + segments;
    if (header > data.byteLength) break;
    if (offset === 0) {
      if (header + 19 > data.byteLength || data.getBigUint64(header) !== 0x4f70757348656164n) {
        throw Error("Missing Opus header");
      }
      preSkip = data.getUint16(header + 10, true);
    }
    if (data.getUint8(offset + 5) & 4) {
      return durationMs((Number(data.getBigInt64(offset + 6, true)) - preSkip) / 48000);
    }
    let next = header;
    for (let i = offset + 27; i < header; i++) next += data.getUint8(i);
    offset = next;
  }
  throw Error("Incomplete Opus");
}

function encoded(buffer: ArrayBuffer) {
  return { blob: new Blob([buffer], { type: "audio/ogg" }), durationMs: opusDuration(buffer) };
}

async function webCodecs(file: File, signal: AbortSignal, progress: (part: number) => void) {
  const { ALL_FORMATS, BlobSource, BufferTarget, Conversion, Input, OggOutputFormat, Output } = await import("mediabunny");
  const input = new Input({ source: new BlobSource(file), formats: ALL_FORMATS });
  const target = new BufferTarget();
  try {
    const audio = await input.getPrimaryAudioTrack();
    if (!audio) throw Error("No audio track");
    const first = Math.max(0, await audio.getFirstTimestamp());
    durationMs(await audio.computeDuration() - first);
    signal.throwIfAborted();
    const output = new Output({ format: new OggOutputFormat(), target });
    const conversion = await Conversion.init({
      input, output, tracks: "primary", video: { discard: true }, tags: {}, showWarnings: false,
      audio: { codec: "opus", sampleRate, numberOfChannels: 1, bitrate, forceTranscode: true },
    });
    if (!conversion.isValid) throw Error("Native codec unavailable");
    conversion.onProgress = progress;
    const cancel = () => { void conversion.cancel().catch(() => {}); };
    signal.throwIfAborted();
    signal.addEventListener("abort", cancel, { once: true });
    try {
      await conversion.execute();
      if (!target.buffer?.byteLength) throw Error("Empty audio");
      return encoded(target.buffer);
    } finally {
      signal.removeEventListener("abort", cancel);
    }
  } finally {
    input.dispose();
  }
}

async function ffmpegOpus(file: File, signal: AbortSignal, progress: (part: number) => void) {
  if (file.size >= 2 ** 31) throw new AudioLimitError();
  const assets = new URL("/media-assets/", location.origin);
  // Ship the browser module as-is so Turbopack does not rewrite its worker URL.
  const moduleUrl = new URL("index.js", assets).href;
  const { FFmpeg, FFFSType }: typeof import("@ffmpeg/ffmpeg") =
    await import(/* webpackIgnore: true */ /* turbopackIgnore: true */ moduleUrl);
  const encoder = new FFmpeg();
  const cancel = () => encoder.terminate();
  signal.throwIfAborted();
  signal.addEventListener("abort", cancel, { once: true });
  try {
    await encoder.load({
      classWorkerURL: new URL("worker.js", assets).href,
      coreURL: new URL("ffmpeg-core.js", assets).href,
      wasmURL: new URL("ffmpeg-core.wasm", assets).href,
    });
    await encoder.createDir("/input");
    await encoder.mount(FFFSType.WORKERFS, { blobs: [{ name: "recording", data: file }] }, "/input");
    const source = "/input/recording";
    const output = "lecture.opus";
    encoder.on("progress", ({ progress: part }) => progress(part));
    const status = await encoder.exec([
      "-i", source, "-map", "0:a:0", "-map_metadata", "-1", "-vn", "-sn", "-dn",
      "-ac", "1", "-ar", String(sampleRate), "-c:a", "libopus", "-b:a", String(bitrate),
      "-t", String(maxSeconds + 1), "-f", "ogg", output,
    ]);
    if (status !== 0) throw Error("Audio conversion failed");
    const bytes = await encoder.readFile(output);
    if (typeof bytes === "string" || !bytes.length) throw Error("Empty audio");
    return encoded(new Uint8Array(bytes).buffer);
  } finally {
    signal.removeEventListener("abort", cancel);
    encoder.terminate();
  }
}

export async function encodeLecture(file: File, signal: AbortSignal, progress: (part: number) => void) {
  let audio: EncodedAudio | undefined;
  if (typeof AudioEncoder !== "undefined" && typeof AudioDecoder !== "undefined") {
    try {
      audio = await webCodecs(file, signal, progress);
    } catch (error) {
      signal.throwIfAborted();
      if (error instanceof AudioLimitError) throw error;
    }
  }
  audio ??= await ffmpegOpus(file, signal, progress);
  signal.throwIfAborted();
  return audio;
}
