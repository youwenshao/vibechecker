import { createHash, createHmac, randomUUID } from "node:crypto";
import { createServer } from "node:http";
import pg from "pg";

const pool = new pg.Pool({ connectionString: process.env.AUTOCUSIS_TEST_DB_URL });
const app = "http://127.0.0.1:4337";
const rest = process.env.AUTOCUSIS_TEST_REST_URL;
const secret = process.env.AUTOCUSIS_TEST_JWT_SECRET;
if (!rest || !secret || !process.env.AUTOCUSIS_TEST_DB_URL) throw new Error("Run the local browser test launcher");
const codes = new Map();
const sessions = new Map();
const used = new Set();
const defaults = {
  daysOff: [], blocked: [], maxDailyMinutes: 0, openSeats: false,
  dayWeight: 0, earlyBefore: 0, earlyWeight: 0, lateAfter: 0, lateWeight: 0,
};

async function body(request) {
  const parts = [];
  for await (const chunk of request) parts.push(chunk);
  return Buffer.concat(parts);
}
function json(response, value, status = 200) {
  response.writeHead(status, { "content-type": "application/json", "cache-control": "no-store" });
  response.end(JSON.stringify(value));
}
function jwt(user) {
  const encode = (value) => Buffer.from(JSON.stringify(value)).toString("base64url");
  const content = `${encode({ alg: "HS256", typ: "JWT" })}.${encode({
    sub: user.id, role: "authenticated", aud: "authenticated", exp: Math.floor(Date.now() / 1000) + 3600,
  })}`;
  return `${content}.${createHmac("sha256", secret).update(content).digest("base64url")}`;
}
function sse(response, delta, reason = "stop") {
  response.writeHead(200, { "content-type": "text/event-stream" });
  for (const data of [
    { choices: [{ index: 0, delta }] }, { choices: [{ index: 0, delta: {}, finish_reason: reason }] },
    { choices: [], usage: { prompt_tokens: 100, completion_tokens: 20, total_tokens: 120 } },
  ]) response.write(`data: ${JSON.stringify(data)}\n\n`);
  response.end("data: [DONE]\n\n");
}
function toolCall(response, name, args) {
  sse(response, { tool_calls: [{ index: 0, id: randomUUID(), type: "function",
    function: { name, arguments: JSON.stringify(args) } }] }, "tool_calls");
}
function deepseek(response, payload) {
  if (!payload.tools?.every((tool) => tool.function.strict === true) ||
    !/^[a-f0-9]{64}$/.test(payload.user_id) ||
    /fixture-private@example.test|Fixture Student|1155123456/.test(JSON.stringify(payload.messages))) {
    return json(response, { error: { message: "Fixture request validation failed" } }, 400);
  }
  const users = payload.messages.filter(({ role }) => role === "user");
  const recent = users.at(-1);
  const text = recent?.content ?? "";
  const previousTool = payload.messages.slice(payload.messages.lastIndexOf(recent) + 1).findLast(({ role }) => role === "tool");
  const zh = payload.messages[0]?.content.includes("Traditional Chinese (Hong Kong)");
  if (/mondays free/i.test(text)) {
    return toolCall(response, "set_constraints", { ...defaults, daysOff: [1] });
  }
  if (/timetable|時間表/i.test(text) && !previousTool) {
    return toolCall(response, "solve_term", { termCode: "2610", courses: [{ code: "CSCI2100", classNumbers: [] }], constraints: defaults });
  }
  if (/save timetable/i.test(text) && previousTool) {
    const id = previousTool.content.match(/"resultId":"([a-f0-9-]+)"/)?.[1];
    if (id) return toolCall(response, "save_plan", { resultId: id });
  }
  if (/degree/i.test(text) && !previousTool) {
    return toolCall(response, "plan_degree", {
      terms: [{ code: "2610", academicYear: 2026, session: "term1" }, { code: "2620", academicYear: 2026, session: "term2" }],
      requiredCourses: ["CSCI2100"], electivePool: [],
    });
  }
  if (/audit/i.test(text) && !previousTool) return toolCall(response, "audit_progress", {});
  if (/look up|查詢/i.test(text) && !previousTool) return toolCall(response, "get_course", { code: "CSCI2100" });
  if (/look up/i.test(text)) return sse(response, { content: "CSCI2100 is offered in term 2610. The catalog also lists term 2620. Here are the CUHK course details." });
  if (/timetable|時間表/i.test(text)) return sse(response, { content: zh ? "CSCI2100 可加入時間表。" : "CSCI2100 fits the published timetable. Check FAKE9999." });
  if (/degree|audit/i.test(text)) return sse(response, { content: "Review the draft requirement results in the plan." });
  return sse(response, { content: zh ? "CSCI2100 的科目資料已載入。" : "Here are the CUHK course details." });
}

createServer(async (request, response) => {
  try {
    const url = new URL(request.url, "http://127.0.0.1:4338");
    const token = request.headers.authorization?.replace(/^Bearer /, "");
    if (url.pathname === "/health") return json(response, {});
    if (url.pathname === "/siteverify") {
      const form = new URLSearchParams((await body(request)).toString());
      const candidate = form.get("response");
      const match = candidate?.match(/^(autocusis_auth|autocusis_turn):([a-f0-9-]+)$/);
      if (!candidate || !match || used.has(candidate)) return json(response, { success: false });
      used.add(candidate);
      return json(response, { success: true, action: match[1], hostname: "127.0.0.1" });
    }
    if (url.pathname === "/deepseek/chat/completions") return deepseek(response, JSON.parse(await body(request)));
    if (url.pathname === "/auth/v1/authorize") {
      const redirect = new URL(url.searchParams.get("redirect_to"));
      const challenge = url.searchParams.get("code_challenge");
      if (redirect.origin !== app || redirect.pathname !== "/api/auth/callback" || !challenge) return json(response, {}, 400);
      const id = randomUUID();
      await pool.query("insert into auth.users(id) values ($1)", [id]);
      const user = {
        id, email: `${id.slice(0, 8)}@example.test`, aud: "authenticated", role: "authenticated",
        app_metadata: { provider: "google" }, user_metadata: { name: "Fixture Student" },
        created_at: new Date().toISOString(),
      };
      const code = randomUUID();
      codes.set(code, { user, challenge });
      redirect.searchParams.set("code", code);
      response.writeHead(302, { location: redirect.href }).end();
      return;
    }
    if (url.pathname === "/auth/v1/token") {
      const { auth_code: code, code_verifier: verifier } = JSON.parse(await body(request));
      const record = codes.get(code);
      if (!record || typeof verifier !== "string" ||
        createHash("sha256").update(verifier).digest("base64url") !== record.challenge) return json(response, { message: "Bad PKCE code" }, 400);
      codes.delete(code);
      const access = jwt(record.user);
      sessions.set(access, record.user);
      return json(response, { access_token: access, refresh_token: randomUUID(), expires_in: 3600, token_type: "bearer", user: record.user });
    }
    if (url.pathname === "/auth/v1/user") {
      return sessions.has(token) ? json(response, sessions.get(token)) : json(response, { message: "Missing session" }, 401);
    }
    if (url.pathname === "/auth/v1/logout") {
      sessions.delete(token);
      return response.writeHead(204).end();
    }
    if (url.pathname.startsWith("/rest/v1/")) {
      const target = new URL(url.pathname.replace("/rest/v1", "") + url.search, rest);
      const headers = new Headers();
      for (const [name, value] of Object.entries(request.headers)) {
        if (value && !["host", "connection", "content-length", "accept-encoding"].includes(name)) headers.set(name, String(value));
      }
      const upstream = await fetch(target, { method: request.method, headers,
        body: ["GET", "HEAD"].includes(request.method) ? undefined : await body(request) });
      const outgoing = {};
      for (const [name, value] of upstream.headers) {
        if (!["content-encoding", "content-length", "transfer-encoding", "connection"].includes(name)) outgoing[name] = value;
      }
      return response.writeHead(upstream.status, outgoing).end(Buffer.from(await upstream.arrayBuffer()));
    }
    return json(response, {}, 404);
  } catch {
    return json(response, { message: "Local fixture failure" }, 500);
  }
}).listen(4338, "127.0.0.1");
