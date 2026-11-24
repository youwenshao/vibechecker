"use client";

import { useTranslations } from "next-intl";
import { useEffect, useRef, useState } from "react";

export type DataAction = "deleteChat" | "deleteAll" | "deleteProfile" | "revoke";

const body = {
  deleteChat: "deleteHistoryBody",
  deleteAll: "deleteHistoryBody",
  deleteProfile: "deleteProfileBody",
  revoke: "revokeBody",
} as const;

function Confirm({
  action,
  exit,
  apply,
}: {
  action: DataAction;
  exit: () => void;
  apply: () => void;
}) {
  const t = useTranslations();
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const node = dialog.current;
    node?.showModal();
    return () => {
      node?.close();
    };
  }, []);
  return (
    <dialog
      ref={dialog}
      onClose={exit}
      aria-labelledby="confirm-title"
      aria-describedby="confirm-body"
    >
      <h2 id="confirm-title">{t(`${action}Title`)}</h2>
      <p id="confirm-body">{t(body[action])}</p>
      <form method="dialog" className="actions">
        <button className="secondary" type="submit">
          {t("cancel")}
        </button>
        <button className="primary" type="button" onClick={apply}>
          {t("confirm")}
        </button>
      </form>
    </dialog>
  );
}

export function DataControls({
  canDeleteChat,
  canDeleteAll,
  hasProfile,
  consent,
  disabled,
  apply,
}: {
  canDeleteChat: boolean;
  canDeleteAll: boolean;
  hasProfile: boolean;
  consent: boolean;
  disabled: boolean;
  apply: (action: DataAction) => void;
}) {
  const t = useTranslations();
  const [confirm, setConfirm] = useState<DataAction>();
  const actions = [
    ...(canDeleteChat ? ["deleteChat" as const] : []),
    ...(canDeleteAll ? ["deleteAll" as const] : []),
    ...(hasProfile ? ["deleteProfile" as const] : []),
    ...(consent ? ["revoke" as const] : []),
  ];
  if (!actions.length) return null;
  return (
    <>
      <details className="manage">
        <summary>{t("settings")}</summary>
        <div className="manage-menu">
          {actions.map((action) => (
            <button
              className="text-button"
              disabled={disabled}
              type="button"
              key={action}
              onClick={() => setConfirm(action)}
            >
              {t(action)}
            </button>
          ))}
        </div>
      </details>
      {confirm ? (
        <Confirm
          action={confirm}
          exit={() => setConfirm(undefined)}
          apply={() => {
            apply(confirm);
            setConfirm(undefined);
          }}
        />
      ) : null}
    </>
  );
}
