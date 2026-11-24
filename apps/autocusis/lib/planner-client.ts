import type { z } from "zod";
import type { TurnEvent } from "./agent/types.ts";
import type { plannerAction, turnRequest, Workspace } from "./planner-contract.ts";

export class PlannerIssue extends Error {
  constructor(public readonly code: string) {
    super(code);
  }
}

async function checked(response: Response) {
  if (response.ok) return response;
  const error = await response.json().catch(() => ({}));
  throw new PlannerIssue(typeof error.error === "string" ? error.error : "unavailable");
}

export async function workspace(target?: string, before?: string): Promise<Workspace> {
  const query = new URLSearchParams();
  if (target) query.set("conversation", target);
  if (before) query.set("before", before);
  const response = await checked(await fetch(`/api/planner?${query}`, { cache: "no-store" }));
  return response.json();
}

export async function sendJson<T = Record<string, never>>(
  path: string,
  action: object,
): Promise<T> {
  const response = await checked(
    await fetch(path, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify(action),
      cache: "no-store",
    }),
  );
  return response.json();
}

export const change = <T>(action: z.infer<typeof plannerAction>) =>
  sendJson<T>("/api/planner", action);

export async function run(
  input: z.infer<typeof turnRequest>,
  consume: (event: TurnEvent) => void,
  signal: AbortSignal,
) {
  const response = await checked(
    await fetch("/api/turn", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify(input),
      cache: "no-store",
      signal,
    }),
  );
  const reader = response.body?.getReader();
  if (!reader) throw new PlannerIssue("unavailable");
  const decoder = new TextDecoder();
  let buffer = "";
  try {
    for (;;) {
      const { value, done } = await reader.read();
      buffer += decoder.decode(value, { stream: !done });
      const lines = buffer.split("\n");
      buffer = lines.pop() ?? "";
      for (const line of lines) if (line) consume(JSON.parse(line) as TurnEvent);
      if (done) break;
    }
    if (buffer) throw new PlannerIssue("unavailable");
  } finally {
    await reader.cancel().catch(() => {});
    reader.releaseLock();
  }
}
