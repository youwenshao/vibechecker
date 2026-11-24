"use client";

import { correspondingSourceUrl } from "@vibechecker/server-kit/source";
import { useTranslations } from "next-intl";
import { type FormEvent, useEffect, useRef, useState } from "react";
import type { z } from "zod";
import type { Receipt } from "../lib/agent/types.ts";
import type { Locale } from "../lib/locales.ts";
import { change, PlannerIssue, run, sendJson, workspace } from "../lib/planner-client.ts";
import type { Pending, profileDraft, Workspace } from "../lib/planner-contract.ts";
import { Challenge } from "./challenge.tsx";
import { type DataAction, DataControls } from "./data-controls.tsx";
import { CatalogResults, PlanPanel, VerifiedReply } from "./plan-panel.tsx";
import { ProfileEditor, ProposalCard } from "./profile.tsx";

const suggestions = ["promptSchedule", "promptCourse", "promptDegree"] as const;
const upstream = "https://github.com/EagleZhen/another-cuhk-course-planner";
const sourceUrl = correspondingSourceUrl(process.env.NEXT_PUBLIC_CORRESPONDING_SOURCE_URL);
const detectorPreviewHost = process.env.NEXT_PUBLIC_VIBECHECKER_PREVIEW_HOST ?? "";
const detectorOrigin = /^[a-z0-9-]+\.vercel\.app$/.test(detectorPreviewHost)
  ? `https://${detectorPreviewHost}`
  : "https://vibechecker.io";

export default function Planner({
  locale,
  siteKey,
  unverifiedBeta,
}: {
  locale: Locale;
  siteKey: string;
  unverifiedBeta: boolean;
}) {
  const t = useTranslations();
  const [state, setState] = useState<Workspace | null>(null);
  const [issue, setIssue] = useState("");
  const [notice, setNotice] = useState("");
  const [draft, setDraft] = useState("");
  const [token, setToken] = useState<string | null>(null);
  const [challengeKey, setChallengeKey] = useState(0);
  const [working, setWorking] = useState<string | null>(null);
  const [acting, setActing] = useState(false);
  const controller = useRef<AbortController | null>(null);
  const retry = useRef<{ id: string; text: string; conversation: string } | null>(null);
  const composer = useRef<HTMLTextAreaElement>(null);
  const dateFormat = new Intl.DateTimeFormat(locale, {
    timeZone: "Asia/Hong_Kong",
    dateStyle: "medium",
  });
  const chatDateFormat = new Intl.DateTimeFormat(locale, {
    timeZone: "Asia/Hong_Kong",
    dateStyle: "medium",
    timeStyle: "medium",
  });
  const signedIn = state?.signedIn ?? false;
  const ready = Boolean(signedIn && state?.consent);
  const busy = acting || working !== null;
  const alternate = locale === "en" ? "zh-HK" : "en";
  const active = state?.activeId ?? undefined;
  const results = state?.turns.flatMap((item) => item.results) ?? [];
  const links = active ? `?conversation=${active}` : "";

  useEffect(() => {
    let active = true;
    const query = new URLSearchParams(window.location.search);
    if (query.get("auth") === "failed") setIssue("auth_failed");
    const id = query.get("conversation") ?? undefined;
    async function load() {
      try {
        const result = await workspace(id);
        if (active) setState(result);
      } catch (error) {
        if (!active) return;
        setIssue(error instanceof PlannerIssue ? error.code : "unavailable");
        if (id) {
          const result = await workspace().catch(() => null);
          if (active) setState(result);
        }
      }
    }
    void load();
    return () => {
      active = false;
      controller.current?.abort();
    };
  }, []);

  function clearChallenge() {
    setToken(null);
    setChallengeKey((value) => value + 1);
  }
  async function refresh(target?: string) {
    const result = await workspace(target);
    setState(result);
    return result;
  }
  function selectUrl(id?: string) {
    const url = new URL(window.location.href);
    url.searchParams.delete("auth");
    if (id) url.searchParams.set("conversation", id);
    else url.searchParams.delete("conversation");
    window.history.replaceState(null, "", url);
  }
  async function perform(action: () => Promise<void>) {
    setActing(true);
    setIssue("");
    setNotice("");
    try {
      await action();
    } catch (error) {
      setIssue(error instanceof PlannerIssue ? error.code : "unavailable");
    } finally {
      setActing(false);
    }
  }
  async function login() {
    if (!token) return;
    await perform(async () => {
      try {
        const { url } = await sendJson<{ url: string }>("/api/auth/start", { locale, token });
        window.location.assign(url);
      } finally {
        clearChallenge();
      }
    });
  }
  async function createChat() {
    const { id } = await change<{ id: string }>({ action: "conversation" });
    await refresh(id);
    selectUrl(id);
    return id;
  }
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!ready || !token || !draft.trim() || busy || controller.current) return;
    const text = draft.trim();
    const signal = new AbortController();
    controller.current = signal;
    setIssue("");
    setNotice("");
    setWorking("");
    try {
      const conversationId = active ?? (await createChat());
      const same = retry.current?.text === text && retry.current.conversation === conversationId;
      const requestId = same ? (retry.current?.id ?? crypto.randomUUID()) : crypto.randomUUID();
      retry.current = { id: requestId, text, conversation: conversationId };
      let receipt: Receipt | undefined;
      await run(
        { conversationId, requestId, text, locale, turnstileToken: token },
        (event) => {
          if (event.type === "started") setWorking(text);
          if (event.type === "done") receipt = event.receipt;
          if (event.type === "rejected") throw new PlannerIssue(event.reason);
        },
        signal.signal,
      );
      if (!receipt) throw new PlannerIssue("unavailable");
      if (receipt.status !== "active") retry.current = null;
      if (receipt.status === "active") throw new PlannerIssue("turn_in_progress");
      if (receipt.status !== "complete" && receipt.status !== "approval_required")
        throw new PlannerIssue(receipt.status);
      setDraft("");
      await refresh(conversationId);
    } catch (error) {
      if (signal.signal.aborted) {
        retry.current = null;
        setNotice("stopped");
      } else {
        setIssue(error instanceof PlannerIssue ? error.code : "unavailable");
      }
    } finally {
      clearChallenge();
      controller.current = null;
      setWorking(null);
    }
  }
  async function reviewProfile(profile: z.infer<typeof profileDraft>) {
    await perform(async () => {
      const conversationId = active ?? (await createChat());
      await change<{ proposal: Pending }>({
        action: "profile",
        conversationId,
        requestId: crypto.randomUUID(),
        profile,
      });
      await refresh(conversationId);
    });
  }
  async function removeConstraint(key: string) {
    if (!active || !ready) return;
    await perform(async () => {
      await change({
        action: "removeConstraint",
        key,
        requestId: crypto.randomUUID(),
        conversationId: active,
      });
      await refresh(active);
    });
  }
  async function decide(proposalId: string, approved: boolean) {
    if (!active) return;
    await perform(async () => {
      const result = await change<{ decision: string }>({
        action: "decide",
        conversationId: active,
        proposalId,
        approved,
      });
      await refresh(active);
      if (result.decision === "applied" || result.decision === "denied") setNotice(result.decision);
      else throw new PlannerIssue(result.decision);
    });
  }
  async function manage(action: DataAction) {
    if (!state || (action === "deleteChat" && !active)) return;
    await perform(async () => {
      if (action === "revoke") {
        await change({ action: "consent", version: state.consentVersion, accepted: false });
        clearChallenge();
      } else if (action === "deleteProfile") {
        await change({ action: "deleteProfile" });
      } else {
        await change({
          action: "deleteHistory",
          conversationId: action === "deleteAll" ? null : state.activeId,
        });
        setDraft("");
        retry.current = null;
      }
      const result = await refresh(
        action === "deleteChat" || action === "deleteAll" ? undefined : active,
      );
      selectUrl(result.activeId ?? undefined);
      setNotice(action === "revoke" ? "revoked" : "deleted");
    });
  }
  return (
    <div className="shell">
      <a href="#workspace" className="skip-link">
        {t("skip")}
      </a>
      <header className="topbar">
        <a className="wordmark" href={`/${locale}${links}`}>
          <span className="brand-icon" aria-hidden="true">
            A
          </span>
          {t("brand")}
        </a>
        <nav className="toolbar" aria-label={t("workspace")}>
          <a
            className="plain-link"
            href={`${detectorOrigin}/${locale}`}
            hrefLang={locale}
            referrerPolicy="no-referrer"
          >
            {t("vibechecker")}
          </a>
          <a href={`/${alternate}${links}`} className="plain-link" lang={alternate}>
            {t("otherLanguage")}
          </a>
          <a href={`/${locale}/privacy`} className="plain-link privacy-nav">
            {t("privacy")}
          </a>
          {signedIn ? (
            <>
              <DataControls
                canDeleteChat={Boolean(active)}
                canDeleteAll={Boolean(state?.conversations.length)}
                hasProfile={Boolean(state?.profile || state?.constraints)}
                consent={Boolean(state?.consent)}
                disabled={busy}
                apply={(action) => void manage(action)}
              />
              <button
                type="button"
                className="text-button"
                disabled={busy}
                onClick={() =>
                  void perform(async () => {
                    await sendJson("/api/auth/sign-out", {});
                    setDraft("");
                    retry.current = null;
                    clearChallenge();
                    selectUrl();
                    await refresh();
                  })
                }
              >
                {t("signOut")}
              </button>
            </>
          ) : null}
        </nav>
      </header>
      <main id="workspace" tabIndex={-1}>
        <div className="workspace-title">
          <div>
            <p className="eyebrow">{t("workspace")}</p>
            <h1>{t("title")}</h1>
          </div>
          {signedIn ? (
            <div className="workspace-actions">
              <div className="history-select">
                <label htmlFor="chat-history">{t("history")}</label>
                <select
                  id="chat-history"
                  value={active ?? ""}
                  disabled={busy}
                  onChange={(event) => {
                    const id = event.target.value;
                    if (id)
                      void perform(async () => {
                        await refresh(id);
                        selectUrl(id);
                        setDraft("");
                        retry.current = null;
                      });
                  }}
                >
                  {!active ? <option value="">{t("noHistory")}</option> : null}
                  {state?.conversations.map(({ id, created_at }) => (
                    <option value={id} key={id}>
                      {t("conversation", { date: chatDateFormat.format(new Date(created_at)) })}
                    </option>
                  ))}
                </select>
              </div>
              <button
                type="button"
                className="secondary new-chat"
                disabled={busy}
                onClick={() =>
                  void perform(async () => {
                    await createChat();
                    setDraft("");
                    retry.current = null;
                  })
                }
              >
                <span aria-hidden="true">+</span> {t("newChat")}
              </button>
            </div>
          ) : null}
        </div>
        <div className="workspace-feedback">
          {unverifiedBeta ? (
            <p className="result-note">
              <strong>{t("betaLabel")}</strong> {t("betaBody")}
            </p>
          ) : null}
          {issue ? (
            <p role="alert" className="issue">
              {t(t.has(`error.${issue}`) ? `error.${issue}` : "error.unavailable")}
            </p>
          ) : null}
          {notice ? (
            <p role="status" className="notice">
              {t(notice)}
            </p>
          ) : null}
        </div>
        <div className="workspace-grid">
          <section className="surface chat-panel" aria-labelledby="chat-heading">
            <header className="panel-heading">
              <span className="section-icon" aria-hidden="true">
                ✦
              </span>
              <h2 id="chat-heading">{t("chat")}</h2>
            </header>
            {!state ? (
              <div className="chat-empty">
                <p role="status">{t("loading")}</p>
                {issue ? (
                  <button
                    type="button"
                    className="secondary"
                    disabled={acting}
                    onClick={() =>
                      void perform(async () => {
                        await refresh();
                      })
                    }
                  >
                    {t("retry")}
                  </button>
                ) : null}
              </div>
            ) : !signedIn ? (
              <div className="admission">
                <h3>{t("signedOut")}</h3>
                <p>{t("signedOutBody")}</p>
                <Challenge
                  key={`auth-${challengeKey}`}
                  siteKey={siteKey}
                  locale={locale}
                  action="autocusis_auth"
                  token={token}
                  onToken={setToken}
                />
                <button
                  type="button"
                  className="primary"
                  disabled={!token || busy}
                  onClick={() => void login()}
                >
                  {t("signIn")} <span aria-hidden="true">↗</span>
                </button>
              </div>
            ) : !state.consent ? (
              <div className="admission">
                <h3>{t("consentTitle")}</h3>
                <p>{t("consentBody")}</p>
                <p className="quiet">
                  {t("consentVersion", { version: state.consentVersion })} ·{" "}
                  <a href={`/${locale}/privacy`}>{t("privacy")}</a>
                </p>
                <button
                  type="button"
                  className="primary"
                  disabled={busy}
                  onClick={() =>
                    void perform(async () => {
                      await change({
                        action: "consent",
                        version: state.consentVersion,
                        accepted: true,
                      });
                      clearChallenge();
                      await refresh(active);
                    })
                  }
                >
                  {t("consentAccept")}
                </button>
              </div>
            ) : null}
            {signedIn && state?.previous ? (
              <div className="earlier">
                <button
                  type="button"
                  className="text-button"
                  disabled={busy}
                  onClick={() =>
                    void perform(async () => {
                      const older = await workspace(active, state.previous ?? undefined);
                      setState((current) =>
                        current
                          ? {
                              ...current,
                              turns: [...older.turns, ...current.turns],
                              previous: older.previous,
                            }
                          : current,
                      );
                    })
                  }
                >
                  {t("earlier")}
                </button>
              </div>
            ) : null}
            {signedIn && state?.turns.length ? (
              <ol className="transcript">
                {state.turns.map((item) => (
                  <li key={item.id} className="turn-pair">
                    <div className="user-message">
                      <span>{t("you")}</span>
                      <p className="message-text">{item.user}</p>
                    </div>
                    {item.reply || item.results.length ? (
                      <div className="assistant-message">
                        <span>{t("assistant")}</span>
                        {item.reply ? <VerifiedReply reply={item.reply} /> : null}
                        <CatalogResults results={item.results} />
                      </div>
                    ) : null}
                  </li>
                ))}
              </ol>
            ) : null}
            {working !== null ? (
              <div className="working" role="status">
                {working ? <p className="message-text">{working}</p> : null}
                <strong>{t("working")}</strong>
              </div>
            ) : null}
            {ready && !state?.turns.length && working === null && !state?.pending.length ? (
              <div className="chat-empty">
                <div className="empty-icon" aria-hidden="true">
                  ✦
                </div>
                <h3>{t("emptyChat")}</h3>
                <p>{t("emptyBody")}</p>
                <div className="suggestions">
                  {suggestions.map((key) => (
                    <button
                      type="button"
                      key={key}
                      disabled={busy}
                      onClick={() => {
                        setDraft(t(key));
                        composer.current?.focus();
                      }}
                    >
                      {t(key)} <span aria-hidden="true">↗</span>
                    </button>
                  ))}
                </div>
              </div>
            ) : null}
            {state?.pending.map((proposal) => (
              <ProposalCard
                key={proposal.id}
                proposal={proposal}
                disabled={busy}
                decide={(id, approved) => void decide(id, approved)}
              />
            ))}
            {ready ? (
              <>
                <form className="composer" onSubmit={(event) => void submit(event)}>
                  <label className="sr-only" htmlFor="message">
                    {t("message")}
                  </label>
                  <textarea
                    id="message"
                    ref={composer}
                    value={draft}
                    onChange={(event) => setDraft(event.target.value)}
                    placeholder={t("placeholder")}
                    rows={2}
                    maxLength={3000}
                    disabled={working !== null}
                  />
                  <div className="composer-actions">
                    <Challenge
                      key={`turn-${challengeKey}`}
                      siteKey={siteKey}
                      locale={locale}
                      action="autocusis_turn"
                      token={token}
                      onToken={setToken}
                    />
                    {working !== null ? (
                      <button
                        type="button"
                        className="secondary"
                        onClick={() => controller.current?.abort()}
                      >
                        {t("stop")}
                      </button>
                    ) : (
                      <button
                        className="primary"
                        type="submit"
                        disabled={!token || !draft.trim() || busy}
                      >
                        {t("send")} <span aria-hidden="true">↑</span>
                      </button>
                    )}
                  </div>
                </form>
                <ProfileEditor
                  profile={state?.profile ?? null}
                  disabled={busy}
                  submit={(profile) => void reviewProfile(profile)}
                  invalid={() => setIssue("invalid_courses")}
                />
              </>
            ) : null}
          </section>
          <PlanPanel
            key={active ?? "new"}
            results={results}
            constraints={state?.constraints ?? null}
            remove={(key) => void removeConstraint(key)}
            readOnly={!ready || busy || !active}
          />
        </div>
      </main>
      <footer className="footer">
        <a href={upstream}>
          {state?.catalog
            ? t("snapshot", { date: dateFormat.format(new Date(state.catalog.date)) })
            : t("snapshotPending")}
        </a>
        <a href={`/${locale}/privacy`}>{t("privacy")}</a>
        {sourceUrl ? <a href={sourceUrl}>{t("sourceCode")}</a> : null}
      </footer>
    </div>
  );
}
