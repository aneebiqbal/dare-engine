"use client";

import { useCallback, useEffect, useState } from "react";
import {
  accountApi,
  accountError,
  type Entitlements,
  type SessionItem,
  type Verification,
} from "@/lib/account-api";
import { Badge, Button, Card, Field, Input, Notice, Skeleton } from "./ui";

function when(iso: string | null): string {
  if (!iso) return "never";
  return iso.slice(0, 16).replace("T", " ") + " UTC";
}

/** "Firefox on macOS"-style label from a stored user agent, or a fallback. */
function deviceLabel(agent: string | null): string {
  if (!agent) return "Unknown browser";
  const browser =
    /Edg\//.test(agent) ? "Edge"
    : /Firefox\//.test(agent) ? "Firefox"
    : /Chrome\//.test(agent) ? "Chrome"
    : /Safari\//.test(agent) ? "Safari"
    : /curl|python|urllib/i.test(agent) ? "Script"
    : "Browser";
  const os =
    /Mac OS X|Macintosh/.test(agent) ? "macOS"
    : /Windows/.test(agent) ? "Windows"
    : /iPhone|iPad/.test(agent) ? "iOS"
    : /Android/.test(agent) ? "Android"
    : /Linux/.test(agent) ? "Linux"
    : "";
  return os ? `${browser} on ${os}` : browser;
}

/* --------------------------------------------------------- email verification */

export function EmailVerification() {
  const [state, setState] = useState<Verification | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    accountApi.verification().then(setState).catch((e) => setError(accountError(e, "Could not load")));
  }, []);

  async function resend() {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const out = await accountApi.requestVerification();
      setNotice(
        out.verified
          ? "Your address is already verified."
          : "A new link has been written to the email outbox. No email provider is set up yet, so ask your administrator for the link.",
      );
    } catch (e) {
      setError(accountError(e, "Could not send a new link"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card>
      <div className="flex flex-col gap-3">
        <div className="flex items-center justify-between gap-3">
          <h3 className="app-h3">Email address</h3>
          {state ? (
            <Badge tone={state.verified ? "success" : "needs"}>
              {state.verified ? "Verified" : "Not verified"}
            </Badge>
          ) : null}
        </div>
        {state === null && !error ? <Skeleton className="h-10" /> : null}
        {state ? (
          <p className="text-sm">
            <span className="font-medium">{state.email ?? "No email on this account"}</span>
            {state.verified && state.verified_at ? (
              <span className="block text-xs text-muted">
                Verified {when(state.verified_at)}
                {state.via === "grandfathered" ? " (account created before verification existed)" : ""}
              </span>
            ) : null}
          </p>
        ) : null}
        {state && !state.verified && state.email ? (
          <Button variant="outline" size="sm" onClick={resend} disabled={busy}>
            {busy ? "Sending…" : "Send a new verification link"}
          </Button>
        ) : null}
        {notice ? <Notice>{notice}</Notice> : null}
        {error ? <Notice tone="warn">{error}</Notice> : null}
      </div>
    </Card>
  );
}

/* ------------------------------------------------------------------- sessions */

export function SessionsPanel() {
  const [items, setItems] = useState<SessionItem[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(() => {
    accountApi
      .sessions()
      .then((r) => setItems(r.items))
      .catch((e) => setError(accountError(e, "Could not load your sessions")));
  }, []);

  useEffect(load, [load]);

  async function revoke(id: string) {
    setBusy(true);
    setError(null);
    try {
      const out = await accountApi.revokeSession(id);
      if (out.current) {
        window.location.href = "/signin";
        return;
      }
      load();
    } catch (e) {
      setError(accountError(e, "Could not sign that session out"));
    } finally {
      setBusy(false);
    }
  }

  async function revokeOthers() {
    setBusy(true);
    setError(null);
    try {
      await accountApi.revokeOtherSessions();
      load();
    } catch (e) {
      setError(accountError(e, "Could not sign the other sessions out"));
    } finally {
      setBusy(false);
    }
  }

  const others = (items ?? []).filter((s) => !s.current).length;
  // A long-lived account can accumulate dozens of sessions; rendering all of
  // them makes the page enormous and shifts everything below it.
  const [expanded, setExpanded] = useState(false);
  const shown = items && !expanded ? items.slice(0, 5) : items;
  return (
    <Card>
      <div className="flex flex-col gap-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h3 className="app-h3">Where you are signed in</h3>
          <Button variant="outline" size="sm" onClick={revokeOthers} disabled={busy || others === 0}>
            Sign out everywhere else
          </Button>
        </div>
        {items === null && !error ? <Skeleton className="h-16" /> : null}
        {items && items.length > 0 ? (
          <ul className="flex flex-col">
            {(shown ?? []).map((s, i) => (
              <li
                key={s.id ?? `session-${i}`}
                className="flex flex-wrap items-center justify-between gap-3 border-b border-border py-2.5 last:border-0"
              >
                <div className="min-w-0">
                  <span className="text-sm font-medium">
                    {deviceLabel(s.user_agent)}
                    {s.current ? <Badge tone="success" className="ml-2">This browser</Badge> : null}
                  </span>
                  <p className="text-xs text-muted">
                    Signed in {when(s.created_at)} · last active {when(s.last_seen_at)}
                    {s.network ? ` · network ${s.network}` : ""}
                  </p>
                </div>
                {s.id ? (
                  <Button variant="ghost" size="sm" onClick={() => revoke(s.id as string)} disabled={busy}>
                    {s.current ? "Sign out" : "Sign out this session"}
                  </Button>
                ) : null}
              </li>
            ))}
          </ul>
        ) : null}
        {items && items.length > 5 ? (
          <button
            type="button"
            className="self-start text-xs font-medium text-accent hover:underline"
            onClick={() => setExpanded((v) => !v)}
            aria-expanded={expanded}
          >
            {expanded ? "Show fewer" : `Show all ${items.length} sessions`}
          </button>
        ) : null}
        <p className="text-xs text-muted">
          Only the network (not your exact address) and the browser name are kept with a session.
        </p>
        {error ? <Notice tone="warn">{error}</Notice> : null}
      </div>
    </Card>
  );
}

/* -------------------------------------------------------------------- privacy */

export function PrivacyPanel({ exportUrl, hasPassword = true }: { exportUrl: string; hasPassword?: boolean }) {
  const [open, setOpen] = useState(false);
  const [password, setPassword] = useState("");
  const [phrase, setPhrase] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function remove() {
    setBusy(true);
    setError(null);
    try {
      await accountApi.deleteAccount(hasPassword ? password : null, phrase);
      window.location.href = "/signin";
    } catch (e) {
      setError(accountError(e, "Could not delete the account"));
      setBusy(false);
    }
  }

  return (
    <Card>
      <div className="flex flex-col gap-3">
        <h3 className="app-h3">Your data</h3>
        <p className="text-sm text-muted">
          Download everything this account owns as one JSON file: channels, ideas, research,
          devices, organizations, sessions and your recent activity. Passwords and tokens are
          never included.
        </p>
        <div>
          <a
            href={exportUrl}
            className="inline-flex min-h-[2.75rem] items-center rounded-full border border-text px-4 py-2 text-sm font-[560] text-muted hover:text-text transition hover:bg-surface-2 hover:text-text"
          >
            Export my data
          </a>
        </div>
        <div className="mt-2 border-t border-border pt-3">
          {open ? (
            <div className="flex flex-col gap-3">
              <p className="text-sm">
                This deletes your account, your channels, ideas, recordings and your personal
                organization. It cannot be undone.
              </p>
              {hasPassword ? (
                <Field label="Current password" hint="Required to delete the account.">
                  <Input
                    type="password"
                    autoComplete="current-password"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                  />
                </Field>
              ) : (
                <Field label='Type "delete my account" to confirm'>
                  <Input value={phrase} onChange={(e) => setPhrase(e.target.value)} />
                </Field>
              )}
              <div className="flex flex-wrap gap-2">
                <Button
                  variant="danger"
                  onClick={remove}
                  disabled={busy || (hasPassword ? !password : !phrase)}
                >
                  {busy ? "Deleting…" : "Delete my account permanently"}
                </Button>
                <Button variant="ghost" onClick={() => setOpen(false)} disabled={busy}>
                  Cancel
                </Button>
              </div>
              {error ? <Notice tone="warn">{error}</Notice> : null}
            </div>
          ) : (
            <Button variant="danger" size="sm" onClick={() => setOpen(true)}>
              Delete account…
            </Button>
          )}
        </div>
      </div>
    </Card>
  );
}

/* ------------------------------------------------------------------ plan/usage */

const ORDER = [
  "research_requests_daily",
  "script_writes_daily",
  "studio_actions_daily",
  "channel_audits_daily",
  "channels",
  "devices",
  "members",
  "paid_credits_daily",
];

export function PlanUsage() {
  const [data, setData] = useState<Entitlements | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    accountApi.entitlements().then(setData).catch((e) => setError(accountError(e, "Could not load your plan")));
  }, []);

  if (error) return <Notice tone="warn">{error}</Notice>;
  if (!data) return <Skeleton className="h-32" />;
  const plan = data.plan ? data.plan[0].toUpperCase() + data.plan.slice(1) : "No plan";
  const rows = ORDER.filter((k) => data.limits[k]).map((k) => [k, data.limits[k]] as const);
  return (
    <Card>
      <div className="flex flex-col gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <h3 className="app-h3">{plan}</h3>
          {data.status ? <Badge tone={data.status === "past_due" ? "needs" : "muted"}>{data.status.replace("_", " ")}</Badge> : null}
          {data.exempt ? <Badge tone="accent">Platform admin: not limited</Badge> : null}
        </div>
        <p className="text-xs text-muted">
          {data.source === "settings"
            ? "No plan is assigned to your active organization; this deployment's default limits apply."
            : data.source === "default_plan"
              ? "Your active organization has no subscription; the default plan applies."
              : "Limits come from your active organization's plan. Billing is not active: plans are set by an administrator."}
        </p>
        <ul className="grid gap-x-6 gap-y-1.5 sm:grid-cols-2">
          {rows.map(([key, row]) => (
            <li key={key} className="flex items-baseline justify-between gap-3 text-sm">
              <span className="text-muted">
                {row.label[0].toUpperCase() + row.label.slice(1)}
                {row.period === "day" ? " today" : ""}
              </span>
              <span className="font-medium tabular-nums">
                {row.used ?? "–"} / {row.limit === null ? "no limit" : row.limit}
              </span>
            </li>
          ))}
        </ul>
        {data.verification_required && !data.email_verified ? (
          <Notice tone="warn">Verify your email address to use research, scripts and audits.</Notice>
        ) : null}
      </div>
    </Card>
  );
}
