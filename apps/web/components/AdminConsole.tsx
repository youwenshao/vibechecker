"use client";
import { useEffect, useState, type FormEvent } from "react";
import { useTranslations } from "next-intl";

type Overview = {
  viewerRole: "operator" | "admin";
  engine: { engine_version?: string; last_seen?: string } | null;
  checks_24h: { quick: number; deep: number };
  checks_7d: { quick: number; deep: number };
  config: { key: string; value: unknown; description: string }[];
  feedback: Record<string, { interested: number; would_pay: number }>;
  invites: {
    code: string;
    label: string;
    uses: number;
    max_uses: number;
    grants_unlimited_days: number;
    revoked: boolean;
  }[];
  audit_log: {
    id: number;
    action: string;
    target_id: string | null;
    metadata: Record<string, unknown>;
    created_at: string;
  }[];
};

type LookedUpUser = {
  id: string;
  email: string;
  role: "user" | "operator" | "admin";
  plan_tier: "free" | "pro" | "unlimited";
  unlimited_access: boolean;
  unlimited_expires_at: string | null;
};

export function AdminConsole() {
  const t = useTranslations("admin");
  const [data, setData] = useState<Overview | null>(null);
  const [status, setStatus] = useState("");
  const [busy, setBusy] = useState(false);

  // Lookup state
  const [email, setEmail] = useState("");
  const [foundUser, setFoundUser] = useState<LookedUpUser | null | undefined>(undefined);
  const [editRole, setEditRole] = useState<"user" | "operator" | "admin">("user");
  const [editTier, setEditTier] = useState<"free" | "pro" | "unlimited">("free");
  const [editUnlimited, setEditUnlimited] = useState(false);
  const [editDays, setEditDays] = useState("30");

  // Invite creation state
  const [code, setCode] = useState("");
  const [label, setLabel] = useState("");
  const [maxUses, setMaxUses] = useState("25");
  const [daysGrant, setDaysGrant] = useState("30");

  async function refresh() {
    const res = await fetch("/api/admin/overview", { cache: "no-store" });
    if (res.ok) setData(await res.json());
  }

  useEffect(() => {
    void refresh();
  }, []);

  async function lookup(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setStatus("");
    try {
      const res = await fetch("/api/admin/users", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ action: "lookup", email }),
      });
      if (!res.ok) throw Error();
      const body = await res.json();
      setFoundUser(body.user);
      if (body.user) {
        setEditRole(body.user.role);
        setEditTier(body.user.plan_tier);
        setEditUnlimited(Boolean(body.user.unlimited_access));
      }
    } catch {
      setStatus(t("error"));
    } finally {
      setBusy(false);
    }
  }

  async function saveUser(event: FormEvent) {
    event.preventDefault();
    if (!foundUser) return;
    setBusy(true);
    setStatus("");
    try {
      const days = editDays.trim() ? Number(editDays) : null;
      const payload: Record<string, unknown> = {
        action: "update",
        targetId: foundUser.id,
        planTier: editTier,
        unlimitedAccess: editUnlimited,
        unlimitedDays: days,
      };
      if (data?.viewerRole === "admin") payload.role = editRole;
      const res = await fetch("/api/admin/users", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify(payload),
      });
      if (!res.ok) throw Error();
      setStatus(t("userSaved"));
      await refresh();
    } catch {
      setStatus(t("error"));
    } finally {
      setBusy(false);
    }
  }

  async function createInvite(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setStatus("");
    try {
      const res = await fetch("/api/admin/invites", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({
          action: "create",
          code: code.trim(),
          label: label.trim(),
          maxUses: Number(maxUses) || 25,
          unlimitedDays: Number(daysGrant) || 30,
        }),
      });
      if (!res.ok) throw Error();
      setCode("");
      setLabel("");
      await refresh();
    } catch {
      setStatus(t("error"));
    } finally {
      setBusy(false);
    }
  }

  async function revokeInvite(targetCode: string) {
    setBusy(true);
    try {
      const res = await fetch("/api/admin/invites", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ action: "revoke", code: targetCode }),
      });
      if (res.ok) await refresh();
    } finally {
      setBusy(false);
    }
  }

  async function toggleFlag(key: string, currentValue: boolean) {
    setBusy(true);
    setStatus("");
    try {
      const res = await fetch("/api/admin/flags", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ key, value: !currentValue }),
      });
      if (!res.ok) throw Error();
      setStatus(t("flagSaved"));
      await refresh();
    } catch {
      setStatus(t("error"));
    } finally {
      setBusy(false);
    }
  }

  const totalFeedback = Object.values(data?.feedback ?? {}).reduce(
    (sum, item) => sum + item.interested + item.would_pay,
    0,
  );
  const engineFresh =
    data?.engine?.last_seen &&
    Date.now() - Date.parse(data.engine.last_seen) < 180_000;

  return (
    <div className="admin-shell">
      <header className="studio-hero">
        <div>
          {data && (
            <span className="studio-badge">{t("roleBadge", { role: data.viewerRole })}</span>
          )}
          <h1>{t("title")}</h1>
          <p>{t("intro")}</p>
        </div>
      </header>

      {status && (
        <p role="status" className="notice">
          {status}
        </p>
      )}

      <section className="kpi-grid" aria-label={t("title")}>
        <div className="kpi-card">
          <span>{t("kpi24h")}</span>
          <strong>
            {(data?.checks_24h.quick ?? 0) + (data?.checks_24h.deep ?? 0)}
          </strong>
        </div>
        <div className="kpi-card">
          <span>{t("kpi7d")}</span>
          <strong>
            {(data?.checks_7d.quick ?? 0) + (data?.checks_7d.deep ?? 0)}
          </strong>
        </div>
        <div className="kpi-card">
          <span>{t("kpiEngine")}</span>
          <strong>
            <span className={engineFresh ? "status-dot" : "status-dot warn"} />
            {engineFresh ? t("engineOnline") : t("engineStale")}
          </strong>
        </div>
        <div className="kpi-card">
          <span>{t("kpiFeedback")}</span>
          <strong>{totalFeedback}</strong>
        </div>
      </section>

      <div className="admin-grid">
        <section className="ops-panel" aria-labelledby="users-heading">
          <h2 id="users-heading">{t("usersTitle")}</h2>
          <form className="inline-form" onSubmit={lookup}>
            <label className="sr-only" htmlFor="admin-lookup-email">
              {t("emailLabel")}
            </label>
            <input
              id="admin-lookup-email"
              type="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder={t("emailLabel")}
            />
            <button type="submit" className="btn" disabled={busy}>
              {t("lookupAction")}
            </button>
          </form>

          {foundUser === null && <p className="status">{t("notFound")}</p>}
          {foundUser && (
            <form onSubmit={saveUser} style={{ display: "grid", gap: 10 }}>
              <p className="t-mono" style={{ fontSize: 13 }}>
                {foundUser.email}
              </p>
              {data?.viewerRole === "admin" && (
                <label style={{ display: "grid", gap: 4 }}>
                  <span>{t("roleLabel")}</span>
                  <select
                    value={editRole}
                    onChange={(e) => setEditRole(e.target.value as "user" | "operator" | "admin")}
                  >
                    <option value="user">user</option>
                    <option value="operator">operator</option>
                    <option value="admin">admin</option>
                  </select>
                </label>
              )}
              <label style={{ display: "grid", gap: 4 }}>
                <span>{t("tierLabel")}</span>
                <select
                  value={editTier}
                  onChange={(e) => setEditTier(e.target.value as "free" | "pro" | "unlimited")}
                >
                  <option value="free">free</option>
                  <option value="pro">pro</option>
                  <option value="unlimited">unlimited</option>
                </select>
              </label>
              <label className="save-choice">
                <input
                  type="checkbox"
                  checked={editUnlimited}
                  onChange={(e) => setEditUnlimited(e.target.checked)}
                />
                {t("unlimitedLabel")}
              </label>
              <label style={{ display: "grid", gap: 4 }}>
                <span>{t("daysLabel")}</span>
                <input
                  type="number"
                  min={1}
                  max={365}
                  value={editDays}
                  onChange={(e) => setEditDays(e.target.value)}
                />
              </label>
              <button type="submit" className="btn btn-primary" disabled={busy}>
                {t("saveUser")}
              </button>
            </form>
          )}
        </section>

        <section className="ops-panel" aria-labelledby="invites-heading">
          <h2 id="invites-heading">{t("invitesTitle")}</h2>
          <form onSubmit={createInvite} style={{ display: "grid", gap: 10 }}>
            <div className="inline-form">
              <label className="sr-only" htmlFor="invite-code-input">
                {t("codeLabel")}
              </label>
              <input
                id="invite-code-input"
                type="text"
                required
                value={code}
                onChange={(e) => setCode(e.target.value)}
                placeholder={t("codeLabel")}
              />
              <label className="sr-only" htmlFor="invite-label-input">
                {t("labelLabel")}
              </label>
              <input
                id="invite-label-input"
                type="text"
                value={label}
                onChange={(e) => setLabel(e.target.value)}
                placeholder={t("labelLabel")}
              />
            </div>
            <div className="inline-form">
              <input
                type="number"
                aria-label={t("maxUsesLabel")}
                min={1}
                max={1000}
                value={maxUses}
                onChange={(e) => setMaxUses(e.target.value)}
              />
              <input
                type="number"
                aria-label={t("daysGrantLabel")}
                min={1}
                max={365}
                value={daysGrant}
                onChange={(e) => setDaysGrant(e.target.value)}
              />
              <button type="submit" className="btn btn-primary" disabled={busy}>
                {t("createInvite")}
              </button>
            </div>
          </form>
          <table className="ops-table">
            <thead>
              <tr>
                <th>{t("codeLabel")}</th>
                <th>{t("maxUsesLabel")}</th>
                <th><span className="sr-only">{t("revokeInvite")}</span></th>
              </tr>
            </thead>
            <tbody>
              {(data?.invites ?? []).length === 0 ? (
                <tr>
                  <td colSpan={3}>{t("noRows")}</td>
                </tr>
              ) : (
                data!.invites.map((inv) => (
                  <tr key={inv.code}>
                    <td>
                      {inv.code} {inv.label ? `(${inv.label})` : ""}
                    </td>
                    <td>
                      {inv.uses}/{inv.max_uses} · {inv.grants_unlimited_days}d
                    </td>
                    <td>
                      {inv.revoked ? (
                        <span>{t("revokedTag")}</span>
                      ) : (
                        <button
                          type="button"
                          className="btn btn-quiet"
                          disabled={busy}
                          onClick={() => void revokeInvite(inv.code)}
                        >
                          {t("revokeInvite")}
                        </button>
                      )}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </section>

        <section className="ops-panel" aria-labelledby="flags-heading">
          <h2 id="flags-heading">{t("flagsTitle")}</h2>
          {(data?.config ?? [])
            .filter((row) => typeof row.value === "boolean")
            .map((row) => (
              <div className="flag-row" key={row.key}>
                <div>
                  <strong className="t-mono">{row.key}</strong>
                  <p className="status">{row.description}</p>
                </div>
                <button
                  type="button"
                  className={row.value ? "btn btn-primary" : "btn"}
                  disabled={busy || data?.viewerRole !== "admin"}
                  onClick={() => void toggleFlag(row.key, Boolean(row.value))}
                >
                  {String(row.value)}
                </button>
              </div>
            ))}
        </section>

        <section className="ops-panel" aria-labelledby="demand-heading">
          <h2 id="demand-heading">{t("demandTableTitle")}</h2>
          <table className="ops-table">
            <tbody>
              {Object.entries(data?.feedback ?? {}).length === 0 ? (
                <tr>
                  <td>{t("noRows")}</td>
                </tr>
              ) : (
                Object.entries(data!.feedback).map(([key, counts]) => (
                  <tr key={key}>
                    <td>{key}</td>
                    <td>{counts.interested}</td>
                    <td>{counts.would_pay}</td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
          <h2 style={{ marginTop: 8 }}>{t("auditTitle")}</h2>
          <table className="ops-table">
            <tbody>
              {(data?.audit_log ?? []).slice(0, 8).map((entry) => (
                <tr key={entry.id}>
                  <td>{entry.action}</td>
                  <td>{entry.target_id ?? "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      </div>
    </div>
  );
}
