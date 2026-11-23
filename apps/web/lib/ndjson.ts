export async function* readNdjson<T>(
  stream: ReadableStream<Uint8Array>,
  parse: (input: unknown) => T,
  maxLineLength = 1024 * 1024,
) {
  const reader = stream.getReader();
  const decoder = new TextDecoder("utf-8", { fatal: true });
  let tail = "";
  const parseLine = (line: string) => {
    if (line.length > maxLineLength) throw Error("Oversized event");
    return parse(JSON.parse(line));
  };
  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      tail += decoder.decode(value, { stream: true });
      let end;
      while ((end = tail.indexOf("\n")) >= 0) {
        if (end) yield parseLine(tail.slice(0, end));
        tail = tail.slice(end + 1);
      }
      if (tail.length > maxLineLength) throw Error("Oversized event");
    }
    tail += decoder.decode();
    if (tail.trim()) yield parseLine(tail);
  } finally {
    await reader.cancel().catch(() => {});
    reader.releaseLock();
  }
}
