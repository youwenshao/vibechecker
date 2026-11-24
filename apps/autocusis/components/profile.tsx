"use client";

import { useTranslations } from "next-intl";
import type { FormEvent } from "react";
import type { z } from "zod";
import type { Profile } from "../lib/agent/types.ts";
import { type Pending, parseCompleted, profileDraft } from "../lib/planner-contract.ts";
import { ConstraintList, PlanPreview } from "./plan-panel.tsx";

export function ProfileEditor({
  profile,
  disabled,
  submit,
  invalid,
}: {
  profile: Profile | null;
  disabled: boolean;
  submit: (profile: z.infer<typeof profileDraft>) => void;
  invalid: () => void;
}) {
  const t = useTranslations();
  function review(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    const completed = parseCompleted(String(fields.get("completed") ?? ""));
    const parsed = profileDraft.safeParse({
      programme: fields.get("programme"),
      intake: fields.get("intake"),
      college: fields.get("college"),
      completed,
    });
    if (parsed.success) submit(parsed.data);
    else invalid();
  }
  return (
    <details className="profile-box">
      <summary>{t("profile")}</summary>
      <form onSubmit={review} className="profile-form" key={JSON.stringify(profile)}>
        <div className="profile-fields">
          <div>
            <label htmlFor="profile-programme">{t("programme")}</label>
            <select
              id="profile-programme"
              name="programme"
              defaultValue={profile?.programme ?? "unknown"}
            >
              {["unknown", "csci", "aist", "chll"].map((key) => (
                <option key={key} value={key}>
                  {t(key)}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label htmlFor="profile-intake">{t("intake")}</label>
            <select id="profile-intake" name="intake" defaultValue={profile?.intake ?? "unknown"}>
              <option value="unknown">{t("unknown")}</option>
              <option>2025-26</option>
              <option>2026-27</option>
            </select>
          </div>
          <div>
            <label htmlFor="profile-college">{t("college")}</label>
            <select
              id="profile-college"
              name="college"
              defaultValue={profile?.college ?? "unknown"}
            >
              <option value="unknown">{t("unknown")}</option>
              <option value="new-asia">{t("newAsia")}</option>
            </select>
          </div>
        </div>
        <div>
          <label htmlFor="profile-completed">{t("completed")}</label>
          <textarea
            id="profile-completed"
            name="completed"
            rows={3}
            aria-describedby="completed-hint"
            maxLength={2400}
            defaultValue={
              profile?.completed.map(({ code, units }) => `${code} ${units}`).join("\n") ?? ""
            }
          />
        </div>
        <p className="quiet" id="completed-hint">
          {t("completedHint")}
        </p>
        <button className="secondary" type="submit" disabled={disabled}>
          {t("profileReview")}
        </button>
      </form>
    </details>
  );
}

const title = {
  update_profile: "reviewProfile",
  set_constraints: "reviewConstraints",
  save_plan: "reviewSave",
} as const;
export function ProposalCard({
  proposal,
  decide,
  disabled,
}: {
  proposal: Pending;
  decide: (id: string, approved: boolean) => void;
  disabled: boolean;
}) {
  const t = useTranslations();
  const profile = proposal.tool === "update_profile" ? proposal.arguments : null;
  return (
    <section className="proposal" aria-labelledby={`proposal-${proposal.id}`}>
      <p className="eyebrow">{t("review")}</p>
      <h3 id={`proposal-${proposal.id}`}>{t(title[proposal.tool])}</h3>
      {profile ? (
        <>
          <dl className="review-fields">
            <div>
              <dt>{t("programme")}</dt>
              <dd>{t(profile.programme)}</dd>
            </div>
            <div>
              <dt>{t("intake")}</dt>
              <dd>{profile.intake === "unknown" ? t("unknown") : profile.intake}</dd>
            </div>
            <div>
              <dt>{t("college")}</dt>
              <dd>{t(profile.college === "new-asia" ? "newAsia" : "unknown")}</dd>
            </div>
          </dl>
          <p>{t("completed")}</p>
          {profile.completed.length ? (
            <ul className="review-courses">
              {profile.completed.map(({ code, units, termCode }) => (
                <li key={code}>
                  <code>{code}</code> · {t("units", { value: units })}
                  {termCode ? ` · ${termCode}` : ""}
                </li>
              ))}
            </ul>
          ) : (
            <p className="quiet">{t("none")}</p>
          )}
        </>
      ) : proposal.tool === "set_constraints" ? (
        <ConstraintList value={proposal.arguments} />
      ) : proposal.tool === "save_plan" ? (
        <details className="catalog-results">
          <summary>{t("planPreview")}</summary>
          <PlanPreview plan={proposal.plan} />
        </details>
      ) : null}
      <div className="actions">
        <button
          type="button"
          className="primary"
          disabled={disabled}
          onClick={() => decide(proposal.id, true)}
        >
          {t("approve")}
        </button>
        <button
          type="button"
          className="secondary"
          disabled={disabled}
          onClick={() => decide(proposal.id, false)}
        >
          {t("reject")}
        </button>
      </div>
    </section>
  );
}
