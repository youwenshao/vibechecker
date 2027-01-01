"use client";
import { useEffect, useState } from "react";
import { useTranslations } from "next-intl";
import { Icon } from "./Icons";

export type FeatureKey =
  | "lecture_notes"
  | "brainrot_video"
  | "autocusis"
  | "spaceship_studio"
  | "rhetorical_coach"
  | "semester_pass"
  | "pro_monthly";

type Counts = { interested: number; would_pay: number };

export function DemandCard({
  featureKey,
  title,
  body,
  compact = false,
}: {
  featureKey: FeatureKey;
  title: string;
  body: string;
  compact?: boolean;
}) {
  const t = useTranslations("demand");
  const [counts, setCounts] = useState<Counts>({ interested: 0, would_pay: 0 });
  const [voted, setVoted] = useState<"interested" | "would_pay" | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(false);

  useEffect(() => {
    let mounted = true;
    fetch("/api/feedback", { cache: "no-store" })
      .then((res) => (res.ok ? res.json() : null))
      .then((data) => {
        const entry = data?.summary?.[featureKey];
        if (mounted && entry) setCounts(entry);
      })
      .catch(() => {});
    return () => {
      mounted = false;
    };
  }, [featureKey]);

  async function submitVote(vote: "interested" | "would_pay") {
    setBusy(true);
    setError(false);
    try {
      const res = await fetch("/api/feedback", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ featureKey, vote }),
      });
      if (!res.ok) throw Error("Feedback failed");
      const data = await res.json();
      if (data?.counts) {
        setCounts({
          interested: data.counts.interested ?? 0,
          would_pay: data.counts.would_pay ?? 0,
        });
      }
      setVoted(vote);
    } catch {
      setError(true);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className={compact ? "alpha-card" : "demand-card"} aria-label={title}>
      <div className="demand-copy">
        <h2>{title}</h2>
        <p>{body}</p>
        <p className="demand-count" role="status">
          {t("votes", { interested: counts.interested, wouldPay: counts.would_pay })}
          {voted ? ` · ${t("thanks")}` : ""}
        </p>
        {error && (
          <p role="alert" className="status">
            {t("error")}
          </p>
        )}
      </div>
      <div className="demand-actions">
        <button
          type="button"
          className={voted === "interested" ? "btn btn-primary" : "btn"}
          disabled={busy}
          onClick={() => void submitVote("interested")}
        >
          <Icon name="check" />
          {t("interested")}
        </button>
        <button
          type="button"
          className={voted === "would_pay" ? "btn btn-primary" : "btn"}
          disabled={busy}
          onClick={() => void submitVote("would_pay")}
        >
          <Icon name="bolt" />
          {t("wouldPay")}
        </button>
      </div>
    </section>
  );
}
