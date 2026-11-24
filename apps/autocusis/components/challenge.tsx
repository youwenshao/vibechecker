"use client";

import Script from "next/script";
import { useTranslations } from "next-intl";
import { useEffect, useRef, useState } from "react";
import type { Locale } from "../lib/locales.ts";

type Turnstile = {
  render(
    container: HTMLElement,
    options: {
      sitekey: string;
      action: string;
      appearance: "interaction-only";
      language: string;
      callback(token: string): void;
      "expired-callback"(): void;
      "error-callback"(): void;
    },
  ): string;
  reset(id: string): void;
  remove(id: string): void;
};
declare global {
  interface Window {
    turnstile?: Turnstile;
  }
}

export function Challenge({
  siteKey,
  locale,
  action,
  token,
  onToken,
}: {
  siteKey: string;
  locale: Locale;
  action: "autocusis_turn" | "autocusis_auth";
  token: string | null;
  onToken: (value: string | null) => void;
}) {
  const t = useTranslations();
  const target = useRef<HTMLDivElement>(null);
  const widget = useRef<string | undefined>(undefined);
  const [ready, setReady] = useState(false);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    const api = window.turnstile;
    if (!ready || !api || !target.current || !siteKey) return;
    try {
      const id = api.render(target.current, {
        sitekey: siteKey,
        action,
        appearance: "interaction-only",
        language: locale === "zh-HK" ? "zh-tw" : "en",
        callback(value) {
          setFailed(false);
          onToken(value);
        },
        "expired-callback"() {
          onToken(null);
          setFailed(true);
        },
        "error-callback"() {
          onToken(null);
          setFailed(true);
        },
      });
      widget.current = id;
      return () => {
        api.remove(id);
        widget.current = undefined;
      };
    } catch {
      setFailed(true);
    }
  }, [action, locale, onToken, ready, siteKey]);
  return (
    <section className="challenge" aria-label={t("challenge")}>
      {siteKey ? (
        <Script
          src="https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit"
          strategy="afterInteractive"
          onReady={() => setReady(true)}
          onError={() => setFailed(true)}
        />
      ) : null}
      <div ref={target} />
      {!siteKey || failed ? (
        <div className="challenge-note" role="status">
          {t("challengeFailed")}
          {widget.current ? (
            <button
              type="button"
              className="text-button"
              onClick={() => {
                setFailed(false);
                if (widget.current) window.turnstile?.reset(widget.current);
              }}
            >
              {t("retry")}
            </button>
          ) : null}
        </div>
      ) : !token ? (
        <div className="challenge-note" role="status">
          {t("challengeLoading")}
        </div>
      ) : null}
    </section>
  );
}
