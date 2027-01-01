import { createServer } from "node:http";
import { createHash, randomUUID } from "node:crypto";

const engineVersion = "e2e-quick";
const stored = new Map();
const cache = new Map();
const heldHeatmaps = new Map();
const codes = new Map(), codeEmails = new Map(), inbox = new Map(), users = new Map(), tokens = new Map();
const usage = new Map();
const profiles = new Map();
const appConfig = new Map([
  ["coach_enabled", { key: "coach_enabled", value: true, description: "Enable opt-in Rhetorical Linter / Inline Coach API" }],
  ["spaceship_enabled", { key: "spaceship_enabled", value: true, description: "Enable Spaceship Guided Writing Studio" }],
  ["lecture_preview_enabled", { key: "lecture_preview_enabled", value: true, description: "Show Lecture & Brainrot Studio workspace preview" }],
  ["autocusis_preview_enabled", { key: "autocusis_preview_enabled", value: true, description: "Show AutoCUSIS workspace preview" }],
]);
const feedbackVotes = new Map(); // featureKey -> Map(voter -> { vote, tier })
const invites = new Map();
const redemptions = new Set();
const auditLog = [];
let coachCalls = 0;
let spaceshipCalls = 0;
let lectureCalls = 0;

const getProfile = (id) => {
  if (!profiles.has(id)) {
    profiles.set(id, { role: "user", plan_tier: "free", unlimited_access: false, unlimited_expires_at: null });
  }
  return profiles.get(id);
};

const feedbackSummaryObj = () => {
  const out = {};
  for (const [fk, voters] of feedbackVotes.entries()) {
    let interested = 0, would_pay = 0;
    for (const v of voters.values()) {
      if (v.vote === "interested") interested++;
      else if (v.vote === "would_pay") would_pay++;
    }
    out[fk] = { interested, would_pay };
  }
  return out;
};

const base64 = value => Buffer.from(JSON.stringify(value)).toString("base64url");
const result = {
  index: 62, interval: { low: 48, high: 75 }, band: "mixed", wordCount: 180,
  lenses:{version:1,gptzero:"mixed",zerogpt:"high",grammarly:"mixed",veriguide:"low"},
  signals: [
    { id: "e1", value: 18.8, humanReference: 25.3 },
    { id: "e2", value: 2.46, humanReference: 2.9 },
    { id: "e6", value: 0.65, humanReference: 0.21 },
    { id: "stylometry", value: 0.46, humanReference: 0.39 },
  ], flags: [],
};

createServer(async (req, res) => {
  const { pathname, searchParams } = new URL(req.url, "http://127.0.0.1");
  const chunks = [];
  for await (const chunk of req) chunks.push(chunk);
  const raw = Buffer.concat(chunks).toString();
  if (pathname.endsWith("/v1/analyze")) {
    const { text, mode } = JSON.parse(raw);
    const event = (value) => res.write(JSON.stringify(value) + "\n");
    res.writeHead(200, { "Content-Type": "application/x-ndjson" });
    const primary = Boolean(req.headers["cf-access-client-id"]);
    const promised = text.startsWith("Missing chunk") ? 3 : 2;
    event({ type: "accepted", engineVersion, chunks: mode === "deep" ? promised : 1, backend: primary ? "mlx-metal" : "mlx-cuda" });
    if (text.startsWith("Failover") && primary) return res.end();
    if (mode === "deep") {
      const words = text.trim().split(/\s+/).length;
      if (words < 300) {
        event({ type: "error", code: "too_short", retryable: false });
        return res.end();
      }
      const sentences = [...text.matchAll(/[^.!?]+[.!?]/g)].map((match, i) => ({
        start: match.index + match[0].length - match[0].trimStart().length,
        end: match.index + match[0].length, score: i % 2 ? .82 : .28, signals: i % 2 ? ["e4", "e5"] : ["e3"],
      }));
      event({ type: "progress", stage: "deep", done: 0, total: 2 });
      event({ type: "sentences", items: sentences.slice(0, 1) });
      if (text.startsWith("Interrupted") && primary) return res.end();
      if (text.startsWith("Stream demo") || text.startsWith("Interrupted browser")) {
        await new Promise((resolve) => {
          const timeout = setTimeout(resolve, 20000);
          heldHeatmaps.set(text.startsWith("Interrupted") ? "interrupted" : "stream", () => { clearTimeout(timeout); resolve(); });
        });
      }
      event({ type: "sentences", items: sentences.slice(1) });
      event({ type: "progress", stage: "deep", done: 2, total: 2 });
      event({ type: "result", result: { ...result, lenses:{...result.lenses,turnitin:"masked"}, wordCount: words, flags: text.startsWith("Full kit") ? ["esl","laundering","invisible","homoglyph"] : ["esl"], sentences,
        signals: [...result.signals, ...["e3", "e4", "e5", "e7"].map((id) => ({id, value: .42, humanReference: .5}))],
      } });
      return res.end();
    }
    event({ type: "progress", stage: "scoring", done: 1, total: 1 });
    if (text.startsWith("Bonjour")) event({ type: "error", code: "not_english", retryable: false });
    else event({ type: "result", result: { ...result, wordCount: text.trim().split(/\s+/).length } });
    res.end();
    return;
  }
  const json = (value) => {
    res.setHeader("Content-Type", "application/json");
    res.end(JSON.stringify(value));
  };
  const input = raw && req.headers["content-type"]?.includes("json") ? JSON.parse(raw) : {};
  const user = users.get(tokens.get(req.headers.authorization?.slice(7)));
  if(pathname.startsWith("/auth/v1/admin/users/")) {
    const id=pathname.split("/").at(-1);
    if(req.method==="GET") return json(users.get(id));
    for(const [key,row] of stored) if(row.p_owner===id) stored.delete(key);
    const old=users.get(id); users.delete(id); profiles.delete(id); return json(old);
  }
  switch (pathname) {
    case "/inbox": return json(inbox.get(searchParams.get("email")) ?? null);
    case "/promote-admin": {
      const targetEmail = searchParams.get("email");
      const role = searchParams.get("role") || "admin";
      for (const u of users.values()) {
        if (u.email === targetEmail) {
          const p = getProfile(u.id);
          p.role = role;
          p.plan_tier = "unlimited";
          p.unlimited_access = true;
          return json({ ok: true, id: u.id, role });
        }
      }
      res.statusCode = 404;
      return json({ ok: false });
    }
    case "/auth/v1/otp": {
      if(!input.gotrue_meta_security?.captcha_token || !input.code_challenge) {res.statusCode=400;return json({});}
      const code=randomUUID();
      codes.set(code,input.code_challenge);
      codeEmails.set(code, input.email);
      const link=new URL(searchParams.get("redirect_to"));link.searchParams.set("code",code);
      inbox.set(input.email,link.href);return json({});
    }
    case "/auth/v1/token": {
      if(!codes.has(input.auth_code) || createHash("sha256").update(input.code_verifier).digest("base64url")!==codes.get(input.auth_code)) {
        res.statusCode=400;return json({});
      }
      codes.delete(input.auth_code);
      const email = codeEmails.get(input.auth_code) ?? `user-${Date.now()}@example.test`;
      codeEmails.delete(input.auth_code);
      const id=randomUUID(), exp=Math.floor(Date.now()/1000)+3600;
      const access=base64({alg:"HS256",typ:"JWT"})+"."+base64({sub:id,exp,role:"authenticated"})+".dGVzdA";
      const member={id,email,aud:"authenticated",role:"authenticated",app_metadata:{},user_metadata:{},created_at:new Date().toISOString()};
      users.set(id,member);tokens.set(access,id);getProfile(id);
      return json({access_token:access,refresh_token:randomUUID(),token_type:"bearer",expires_in:3600,expires_at:exp,user:member});
    }
    case "/auth/v1/authorize": {
      if(searchParams.get("provider")!=="google" || !searchParams.get("code_challenge")) {res.statusCode=400;return json({});}
      const code=randomUUID(), callback=new URL(searchParams.get("redirect_to"));
      codes.set(code,searchParams.get("code_challenge"));callback.searchParams.set("code",code);
      res.writeHead(302,{location:callback.href});return res.end();
    }
    case "/auth/v1/user":
      if(!user){res.statusCode=401;return json({message:"No session"});}return json(user);
    case "/auth/v1/logout": return json({});
    case "/rest/v1/rpc/claim_check": {
      const row=stored.get(input.p_id);
      if(!row || row.p_owner || row.p_claim_hash!==input.p_hash)return json(false);
      row.p_owner=input.p_owner;row.p_claim_hash=null;return json(true);
    }
    case "/rest/v1/checks": {
      const owner=searchParams.get("user_id")?.slice(3), id=searchParams.get("id")?.slice(3);
      const rows=[...stored.values()].filter(row=>row.p_owner===owner && (!id || row.p_id===id));
      if(req.method==="DELETE") {
        if(!user || user.id!==owner){res.statusCode=403;return json({});}
        for(const row of rows)stored.delete(row.p_id);return json(null);
      }
      return json(rows.reverse().map(row=>({id:row.p_id,mode:row.p_mode,engine_version:row.p_version,
        word_count:row.p_result.wordCount,index:row.p_result.index,band:row.p_result.band,interval:row.p_result.interval,
        result:row.p_result,expires_at:new Date(Date.now()+30*86400000).toISOString()})));
    }
    case "/rest/v1/rpc/read_saved_essay": {
      const row=stored.get(input.p_id);return json(row?.p_owner===input.p_owner ? row.p_envelope : null);
    }
    case "/continue-heatmap": heldHeatmaps.get(searchParams.get("fixture") ?? "stream")?.(); return json(true);
    case "/health": return json({ ok: true });
    case "/stored": return json(stored.get(searchParams.get("id")) ?? null);
    case "/siteverify": {
      const params = new URLSearchParams(raw);
      const token = req.headers["content-type"]?.includes("application/json") ? JSON.parse(raw).response : params.get("response");
      return json({ success: ["browser-test-token", "browser-deep-token","auth-test-token"].includes(token), hostname: "127.0.0.1", action: token==="auth-test-token" ? "auth_check" : token === "browser-deep-token" ? "deep_check" : "quick_check" });
    }
    case "/rest/v1/rpc/device_usage": return json(usage.get(input.p_device)??{quick:0,deep:0});
    case "/rest/v1/rpc/check_quota": {
      if (input.p_unlimited) return json(true);
      const counts=usage.get(input.p_device)??{quick:0,deep:0};
      counts[input.p_mode]=(counts[input.p_mode]??0)+1;usage.set(input.p_device,counts);return json(true);
    }
    case "/rest/v1/rpc/get_viewer_entitlement": {
      const p = getProfile(input.p_user);
      const effective_unlimited = p.role === "admin" || p.role === "operator" ||
        ((p.unlimited_access || p.plan_tier === "unlimited") && (!p.unlimited_expires_at || Date.parse(p.unlimited_expires_at) > Date.now()));
      return json({ ...p, effective_unlimited });
    }
    case "/rest/v1/rpc/public_flags": {
      const out = {};
      for (const [k, v] of appConfig.entries()) out[k] = v.value;
      return json(out);
    }
    case "/rest/v1/rpc/feature_feedback_summary": return json(feedbackSummaryObj());
    case "/rest/v1/rpc/record_feature_feedback": {
      if (!feedbackVotes.has(input.p_feature_key)) feedbackVotes.set(input.p_feature_key, new Map());
      const voters = feedbackVotes.get(input.p_feature_key);
      voters.set(input.p_user_id ? `u:${input.p_user_id}` : `d:${input.p_device_hash}`, {
        vote: input.p_vote,
        tier: input.p_tier_choice,
      });
      const summary = feedbackSummaryObj()[input.p_feature_key] ?? { interested: 0, would_pay: 0 };
      return json({ feature_key: input.p_feature_key, ...summary });
    }
    case "/rest/v1/rpc/redeem_alpha_invite": {
      const code = String(input.p_code || "").trim().toUpperCase();
      const inv = invites.get(code);
      if (!inv || inv.revoked) return json({ ok: false, reason: "invalid" });
      if (inv.uses >= inv.max_uses) return json({ ok: false, reason: "exhausted" });
      if (redemptions.has(`${code}:${input.p_user_id}`)) return json({ ok: false, reason: "already_redeemed" });
      inv.uses++;
      redemptions.add(`${code}:${input.p_user_id}`);
      const p = getProfile(input.p_user_id);
      p.plan_tier = inv.grants_tier;
      p.unlimited_access = true;
      p.unlimited_expires_at = new Date(Date.now() + inv.grants_unlimited_days * 86400000).toISOString();
      auditLog.unshift({ id: auditLog.length + 1, action: "redeem_invite", target_id: code, metadata: {}, created_at: new Date().toISOString() });
      return json({ ok: true, plan_tier: p.plan_tier, unlimited_expires_at: p.unlimited_expires_at });
    }
    case "/rest/v1/rpc/admin_overview": {
      return json({
        engine: { engine_version: engineVersion, last_seen: new Date().toISOString() },
        checks_24h: { quick: stored.size, deep: 0 },
        checks_7d: { quick: stored.size, deep: 0 },
        config: [...appConfig.values()],
        feedback: feedbackSummaryObj(),
        invites: [...invites.values()],
        audit_log: auditLog.slice(0, 25),
      });
    }
    case "/rest/v1/rpc/admin_lookup_user": {
      const q = String(input.p_email || "").trim().toLowerCase();
      for (const u of users.values()) {
        if (String(u.email || "").toLowerCase() === q) {
          const p = getProfile(u.id);
          return json({ id: u.id, email: u.email, created_at: u.created_at, last_sign_in_at: u.created_at, ...p });
        }
      }
      return json(null);
    }
    case "/rest/v1/rpc/admin_update_profile": {
      const p = getProfile(input.p_target);
      if (input.p_role) p.role = input.p_role;
      p.plan_tier = input.p_plan_tier;
      p.unlimited_access = input.p_unlimited;
      p.unlimited_expires_at = input.p_unlimited_expires_at;
      auditLog.unshift({ id: auditLog.length + 1, action: "update_profile", target_id: input.p_target, metadata: p, created_at: new Date().toISOString() });
      return json({ id: input.p_target, ...p });
    }
    case "/rest/v1/rpc/admin_upsert_config": {
      const prev = appConfig.get(input.p_key);
      appConfig.set(input.p_key, { key: input.p_key, value: input.p_value, description: prev?.description ?? "" });
      auditLog.unshift({ id: auditLog.length + 1, action: "upsert_config", target_id: input.p_key, metadata: { value: input.p_value }, created_at: new Date().toISOString() });
      return json({ key: input.p_key, value: input.p_value });
    }
    case "/rest/v1/rpc/admin_create_invite": {
      const code = String(input.p_code || "").trim().toUpperCase();
      const inv = { code, label: input.p_label ?? "", grants_tier: "unlimited", grants_unlimited_days: input.p_unlimited_days ?? 30, max_uses: input.p_max_uses ?? 25, uses: 0, revoked: false };
      invites.set(code, inv);
      auditLog.unshift({ id: auditLog.length + 1, action: "create_invite", target_id: code, metadata: inv, created_at: new Date().toISOString() });
      return json(inv);
    }
    case "/rest/v1/rpc/admin_revoke_invite": {
      const code = String(input.p_code || "").trim().toUpperCase();
      const inv = invites.get(code);
      if (inv) inv.revoked = true;
      auditLog.unshift({ id: auditLog.length + 1, action: "revoke_invite", target_id: code, metadata: {}, created_at: new Date().toISOString() });
      return json({ code, revoked: true });
    }
    case "/rest/v1/rpc/use_retry": return json(true);
    case "/coach-calls": return json({ count: coachCalls });
    case "/spaceship-calls": return json({ count: spaceshipCalls });
    case "/lecture-calls": return json({ count: lectureCalls });
    case "/v1/chat/completions": {
      const systemContent = String(input?.messages?.[0]?.content ?? "");
      if (systemContent.includes("Lecture Studio")) {
        lectureCalls += 1;
        const lecturePayload = {
          title: "CSCI3100 · Amortized Analysis Clean Notes",
          summary: "Aggregate accounting and potential methods guarantee O(1) amortized append cost across table doubling.",
          takeaways: [
            "Doubling capacity keeps total copy work bounded by 3n across n appends.",
            "Potential function Φ(D_i) = 2 * size_i - capacity_i stays non-negative.",
            "Ordinary constant-time pushes prepay the next reallocation burst.",
          ],
          glossary: [
            {
              term: "Amortized cost",
              zhTerm: "攤還成本",
              definition: "Worst-case average cost per operation over a full sequence.",
            },
            {
              term: "Potential method",
              zhTerm: "勢能法",
              definition: "Maps stored credit to a potential function Φ.",
            },
          ],
          storyboard: [
            {
              id: "l1",
              headline: "Doubling Bound",
              visual: "∑ 2^k < 2n ⇒ T(n) ≤ 3n",
              captionTop: "BOUNDED RESIZE COPIES",
              captionBottom: "KEEP APPENDS O(1)",
              narration: "Each array doubling costs n once, separated by exponentially wider intervals.",
              durationSec: 10,
            },
            {
              id: "l2",
              headline: "Potential Bank Check",
              visual: "Φ(D_i) = 2s_i − c_i ≥ 0",
              captionTop: "PHI STORED CREDIT",
              captionBottom: "PAYS NEXT REALLOCATION",
              narration: "Right before doubling, saved potential equals the exact copy cost.",
              durationSec: 12,
            },
          ],
        };
        return json({
          id: "mock-lec-" + lectureCalls,
          choices: [{ message: { role: "assistant", content: JSON.stringify(lecturePayload) } }],
        });
      }
      if (systemContent.includes("Spaceship")) {
        spaceshipCalls += 1;
        let locked = ["epistemic friction"];
        try {
          const parsedUser = JSON.parse(String(input?.messages?.[1]?.content ?? "{}"));
          if (Array.isArray(parsedUser.lockedPhrases) && parsedUser.lockedPhrases.length) {
            locked = parsedUser.lockedPhrases.slice(0, 3);
          }
        } catch { /* keep default */ }
        const firstAnchor = locked[0] ?? "epistemic friction";
        const secondAnchor = locked[1] ?? firstAnchor;
        const shipPayload = {
          steeringSummary: "Anchored on high-weight opening thesis and formal evidentiary cadence.",
          branches: [
            {
              id: "b1",
              title: "Causal mechanism",
              text: `Without coordinated substation capacity across the ${secondAnchor}, electric fleets stall before peak evening demand.`,
              move: "Traces the mechanism tying procurement to infrastructure capacity.",
              lockedUsed: [secondAnchor],
            },
            {
              id: "b2",
              title: "Empirical counter-check",
              text: `Conversely, transit corridors that pair ${firstAnchor} with metered feeder schedules maintain reliable headways across ${secondAnchor} bottlenecks.`,
              move: "Tests an empirical boundary condition while keeping key concepts intact.",
              lockedUsed: locked.slice(0, 2),
            },
            {
              id: "b3",
              title: "Institutional audit",
              text: `Publishing route-level latency audits prevents automated summaries from masking real trade-offs inside ${firstAnchor}.`,
              move: "Shifts toward verifiable institutional accountability.",
              lockedUsed: [firstAnchor],
            },
          ],
        };
        return json({
          id: "mock-ship-" + spaceshipCalls,
          choices: [{ message: { role: "assistant", content: JSON.stringify(shipPayload) } }],
        });
      }
      coachCalls += 1;
      const payload = {
        summary: "The selected sentence uses balanced abstract nouns where a concrete mechanism would read more naturally.",
        issues: [
          {
            category: "abstraction",
            label: "Abstract subject",
            quote: "Stream demo 😀 at the café.",
            why: "Reads like an illustrative placeholder rather than a specific empirical claim.",
            suggestion: "Name the exact actor, setting, or observed evidence in this clause.",
          },
          {
            category: "cadence",
            label: "Uniform clause rhythm",
            quote: "at the café.",
            why: "Repeating fixed sentence cadence can mimic template phrasing.",
            suggestion: "Vary clause opening with the cause or timeframe first.",
          },
        ],
        rewrites: [
          {
            angle: "Concrete observation",
            text: "Before morning rush hour began, the café table already held three marked transit maps.",
            rationale: "Grounds the sentence in a verifiable physical detail while preserving voice.",
          },
          {
            angle: "Direct causal revision",
            text: "Our field notes from the harbour café tracked how commuter delays reshaped morning foot traffic.",
            rationale: "Connects location directly to your analytical argument.",
          },
        ],
        authorPrompt: "Which primary observation or seminar reading anchored this example in your draft?",
      };
      return json({
        id: "mock-chat-" + coachCalls,
        choices: [{ message: { role: "assistant", content: JSON.stringify(payload) } }],
      });
    }
    case "/rest/v1/engine_status": return json([{ last_seen: new Date().toISOString() }]);
    case "/rest/v1/result_cache": {
      const hit = cache.get(searchParams.get("key")?.replace(/^eq\./, ""));
      return json(hit ? [hit] : []);
    }
    case "/rest/v1/rpc/store_account_check": {
      const check = JSON.parse(raw);
      stored.set(check.p_id, check);
      cache.set(check.p_key, {result: check.p_result, backend: check.p_backend});
      return json(null);
    }
    default: res.statusCode = 404; return json({});
  }
}).listen(4328, "127.0.0.1");
