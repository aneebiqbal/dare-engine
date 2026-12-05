"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { api, ApiError, type IntegrationKey, type KeyStatusResponse } from "@/lib/api";
import {
  Badge,
  Button,
  Card,
  Input,
  Notice,
  PageState,
  StatusDot,
  useToast,
} from "./ui";

const STATUS_TONE: Record<IntegrationKey["status"], "success" | "danger" | "accent" | "muted"> = {
  connected: "success",
  invalid: "danger",
  unreachable: "accent",
  untested: "muted",
};

const STATUS_LABEL: Record<IntegrationKey["status"], string> = {
  connected: "Connected",
  invalid: "Invalid",
  unreachable: "Unreachable",
  untested: "Not tested",
};

function KeyRow({ integration, onChanged }: { integration: IntegrationKey; onChanged: () => void }) {
  const toast = useToast();
  const [value, setValue] = useState("");
  const [busy, setBusy] = useState(false);
  const [testing, setTesting] = useState(false);
  const [message, setMessage] = useState<{ tone: "info" | "warn"; text: string } | null>(null);

  async function save() {
    if (!value.trim()) return;
    setBusy(true);
    setMessage(null);
    try {
      const res = await api.adminSaveKey(integration.name, value.trim());
      setValue("");
      setMessage({ tone: "info", text: `Saved as ${res.masked}. Run Test to confirm it works.` });
      toast(`${integration.label} saved`, "success");
      onChanged();
    } catch (e) {
      setMessage({ tone: "warn", text: e instanceof Error ? e.message : "Could not save" });
    } finally {
      setBusy(false);
    }
  }

  async function test() {
    setTesting(true);
    setMessage(null);
    try {
      const res = await api.adminTestKey(integration.name);
      setMessage({ tone: res.ok ? "info" : "warn", text: res.detail });
      onChanged();
    } catch (e) {
      setMessage({ tone: "warn", text: e instanceof Error ? e.message : "Test failed" });
    } finally {
      setTesting(false);
    }
  }

  async function remove() {
    setBusy(true);
    setMessage(null);
    try {
      await api.adminRemoveKey(integration.name);
      toast(`${integration.label} removed`, "success");
      onChanged();
    } catch (e) {
      setMessage({ tone: "warn", text: e instanceof Error ? e.message : "Could not remove" });
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex flex-col gap-3 rounded-md bg-surface p-4 ring-surface">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
        <StatusDot tone={STATUS_TONE[integration.status]} label={STATUS_LABEL[integration.status]} />
        <span className="text-sm font-medium">{integration.label}</span>
        <Badge tone={STATUS_TONE[integration.status]}>{STATUS_LABEL[integration.status]}</Badge>
        {integration.source !== "none" && (
          <Badge tone="muted">{integration.source === "stored" ? "saved" : "from .env"}</Badge>
        )}
        <span className="ml-auto font-mono text-xs text-muted">
          {integration.masked || "no key"}
        </span>
      </div>

      <div className="flex flex-wrap items-center gap-3 text-xs text-muted">
        <a
          href={integration.docs}
          target="_blank"
          rel="noreferrer"
          className="text-text underline decoration-border underline-offset-4 hover:text-accent"
        >
          Where to get this
        </a>
        {integration.tested_at && (
          <span>Last tested {integration.tested_at.slice(0, 19).replace("T", " ")}</span>
        )}
      </div>

      <div className="flex flex-col gap-2 sm:flex-row">
        <Input
          type="password"
          autoComplete="off"
          value={value}
          onChange={(e) => setValue(e.target.value)}
          placeholder={integration.configured ? "Replace the saved key" : "Paste the key"}
          aria-label={`${integration.label} value`}
        />
        <div className="flex shrink-0 flex-wrap gap-2">
          <Button size="sm" variant="outline" onClick={save} disabled={busy || !value.trim()}>
            Save
          </Button>
          <Button size="sm" variant="outline" onClick={test} disabled={testing || !integration.configured}>
            {testing ? "Testing…" : "Test"}
          </Button>
          {integration.source === "stored" && (
            <Button size="sm" variant="ghost" onClick={remove} disabled={busy}>
              Remove
            </Button>
          )}
        </div>
      </div>

      {message && <Notice tone={message.tone}>{message.text}</Notice>}
    </div>
  );
}

function SocialCrawlPanel({ onChanged }: { onChanged: () => void }) {
  const toast = useToast();
  const [data, setData] = useState<Awaited<ReturnType<typeof api.adminSocialcrawl>> | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      setData(await api.adminSocialcrawl());
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not load SocialCrawl");
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  async function saveSettings(patch: Record<string, unknown>) {
    setBusy(true);
    try {
      await api.adminSocialcrawlPatch(patch);
      toast("SocialCrawl settings saved", "success");
      await load();
      onChanged();
    } catch (e) {
      toast(e instanceof Error ? e.message : "Could not save settings", "danger");
    } finally {
      setBusy(false);
    }
  }

  async function test(mode: "connection" | "live") {
    setBusy(true);
    try {
      const res = await api.adminSocialcrawlTest(
        mode === "connection"
          ? { mode }
          : { mode, query: "DaVinci Resolve tutorial", platforms: ["youtube", "reddit"] },
      );
      toast(
        mode === "connection"
          ? `Connected · balance ${String((res.balance as { balance?: number } | undefined)?.balance ?? "—")}`
          : `Live search used ${res.credits_used ?? 0} credit(s)`,
        "success",
      );
      await load();
      onChanged();
    } catch (e) {
      toast(e instanceof Error ? e.message : "SocialCrawl test failed", "danger");
    } finally {
      setBusy(false);
    }
  }

  const settings = data?.settings || {};
  const balance = data?.balance as { balance?: number; checkout_url?: string } | null;
  const multiPlatforms = Array.isArray(settings.multi_platforms)
    ? (settings.multi_platforms as string[])
    : [];
  const disabledPlatforms = Array.isArray(settings.disabled_platforms)
    ? (settings.disabled_platforms as string[])
    : ["hackernews"];

  return (
    <div className="flex flex-col gap-3 rounded-md bg-surface p-4 ring-surface">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 className="text-sm font-semibold">SocialCrawl control</h3>
          <p className="text-xs text-muted">
            Primary multi-platform research via /v1/search/multi. Connection test costs 0 credits.
            Hacker News is always excluded. Auto-recharge stays off unless separately authorized.
          </p>
        </div>
        <div className="flex flex-col items-end gap-1">
          <a
            href="https://www.socialcrawl.dev/dashboard/api"
            target="_blank"
            rel="noreferrer"
            className="text-xs text-accent hover:underline"
          >
            Open SocialCrawl dashboard
          </a>
          <a
            href="https://www.socialcrawl.dev/docs/quickstart.md"
            target="_blank"
            rel="noreferrer"
            className="text-xs text-muted hover:underline"
          >
            Official setup docs
          </a>
        </div>
      </div>
      {error ? <Notice tone="warn">{error}</Notice> : null}
      {!data ? (
        <p className="text-xs text-muted">Loading…</p>
      ) : (
        <>
          <dl className="grid gap-2 text-xs sm:grid-cols-4">
            <div>
              <dt className="text-muted">Configured</dt>
              <dd>{data.configured ? "yes" : "no key — save above"}</dd>
            </div>
            <div>
              <dt className="text-muted">Balance</dt>
              <dd>
                {balance?.balance != null
                  ? `${balance.balance} credits`
                  : data.balance_error || "—"}
              </dd>
            </div>
            <div>
              <dt className="text-muted">Used today</dt>
              <dd>
                {data.today.credits_used} / {String(settings.daily_budget ?? "—")}
              </dd>
            </div>
            <div>
              <dt className="text-muted">Per-run / live-test cap</dt>
              <dd>
                {String(settings.per_run_budget ?? "—")} / {String(settings.live_test_budget ?? "—")}
              </dd>
            </div>
          </dl>
          <div className="grid gap-2 sm:grid-cols-3">
            {(
              [
                ["daily_budget", "Daily budget", settings.daily_budget],
                ["per_run_budget", "Per-run budget", settings.per_run_budget],
                ["live_test_budget", "Live-test budget", settings.live_test_budget],
              ] as const
            ).map(([key, label, value]) => (
              <label key={key} className="flex flex-col gap-1 text-xs">
                <span className="text-muted">{label}</span>
                <input
                  type="number"
                  min={0}
                  className="rounded border border-border bg-bg px-2 py-1 font-mono text-xs"
                  defaultValue={Number(value ?? 0)}
                  disabled={busy}
                  onBlur={(e) => {
                    const next = Number(e.target.value);
                    if (!Number.isFinite(next) || next === Number(value)) return;
                    void saveSettings({ [key]: next });
                  }}
                />
              </label>
            ))}
          </div>
          <div className="flex flex-col gap-1">
            <span className="text-xs text-muted">Supported multi platforms</span>
            <p className="text-[11px] text-muted">
              {multiPlatforms.length
                ? multiPlatforms.join(", ")
                : "tiktok, instagram, youtube, reddit, threads, twitter, facebook, linkedin, telegram"}
              . Disabled: {disabledPlatforms.join(", ") || "hackernews"}.
            </p>
          </div>
          {data.by_channel?.length ? (
            <div className="flex flex-col gap-1">
              <span className="text-xs text-muted">Credits by channel (30d)</span>
              <ul className="max-h-24 overflow-auto text-[11px] text-muted">
                {data.by_channel.slice(0, 6).map((row) => (
                  <li key={String(row.channel_id)} className="font-mono">
                    {String(row.channel_id).slice(0, 8)}… · {String(row.credits_used)} cr ·{" "}
                    {String(row.requests)} req
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
          <div className="flex flex-wrap gap-2">
            <Button
              size="sm"
              variant={settings.enabled ? "outline" : "primary"}
              disabled={busy || !data.configured}
              onClick={() => void saveSettings({ enabled: !settings.enabled })}
            >
              {settings.enabled ? "Disable for research" : "Enable for research"}
            </Button>
            <Button size="sm" variant="outline" disabled={busy || !data.configured} onClick={() => void test("connection")}>
              Test connection (0 cr)
            </Button>
            <Button size="sm" variant="outline" disabled={busy || !data.configured} onClick={() => void test("live")}>
              Test search (≤{String(settings.live_test_budget ?? 3)} cr)
            </Button>
          </div>
          {data.history?.length ? (
            <div className="flex flex-col gap-1">
              <span className="text-xs text-muted">Recent requests</span>
              <ul className="max-h-40 overflow-auto text-[11px] text-muted">
                {data.history.slice(0, 8).map((row) => (
                  <li key={String(row.id)} className="border-b border-border py-1 font-mono">
                    {String(row.created_at || "").slice(0, 19)} · {String(row.purpose)} ·{" "}
                    {String(row.status)} · {String(row.credits_used ?? 0)} cr
                    {Array.isArray(row.platforms) && row.platforms.length
                      ? ` · ${(row.platforms as string[]).join("+")}`
                      : ""}
                    {row.error ? ` · ${String(row.error).slice(0, 80)}` : ""}
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
        </>
      )}
    </div>
  );
}

// --- provider status ---------------------------------------------------------

type ProviderQuota = {
  used?: number | null;
  limit?: number | null;
  unit?: string;
  period?: string;
  resets_at?: string;
  source?: string;
  note?: string;
  provider?: {
    used?: number | null;
    limit?: number | null;
    remaining?: number | null;
    unit?: string;
    plan?: string | null;
    error?: string;
    error_kind?: string;
    checked_at?: string;
    top_up_url?: string | null;
  };
};

type ProviderStatus = {
  id: string;
  label: string;
  routing_position: number;
  cost: string;
  configured: boolean;
  enabled: boolean;
  state: string;
  message: string;
  last_result: {
    ok: boolean | null;
    http_status: number | null;
    kind: string | null;
    reason: string | null;
    checked_at: string | null;
  } | null;
  blocked_until: string | null;
  quota: ProviderQuota | null;
  setup: { docs: string | null; env: string | null; settings_field: string | null; steps: string };
};

type ProviderStatusResponse = { providers: ProviderStatus[]; routing: string; live_usage_checked: boolean };

async function fetchProviders(live: boolean): Promise<ProviderStatusResponse> {
  // Same browser path as lib/research-api.ts: the web app's /api proxy, session cookie.
  const res = await fetch(`/api/admin/keys/providers${live ? "?live=true" : ""}`, { cache: "no-store" });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const data = await res.json();
      const raw = data?.error?.message ?? data?.detail ?? data;
      detail = typeof raw === "string" ? raw : JSON.stringify(raw);
    } catch {
      /* keep statusText */
    }
    throw new ApiError(res.status, detail);
  }
  return (await res.json()) as ProviderStatusResponse;
}

const STATE_TONE: Record<string, "success" | "danger" | "accent" | "muted"> = {
  ok: "success",
  untested: "muted",
  not_configured: "muted",
  disabled: "muted",
  quota_exhausted: "accent",
  rate_limited: "accent",
  budget_exhausted: "accent",
  credits_exhausted: "danger",
  key_rejected: "danger",
  provider_error: "accent",
  unreachable: "accent",
  error: "danger",
};

const STATE_LABEL: Record<string, string> = {
  ok: "Working",
  untested: "Not used yet",
  not_configured: "Not configured",
  disabled: "Disabled",
  quota_exhausted: "Quota used up",
  rate_limited: "Rate limited",
  budget_exhausted: "App budget reached",
  credits_exhausted: "No credits",
  key_rejected: "Key rejected",
  provider_error: "Provider error",
  unreachable: "Unreachable",
  error: "Error",
};

function when(iso: string | null | undefined): string {
  return iso ? `${iso.slice(0, 16).replace("T", " ")} UTC` : "";
}

function quotaText(q: ProviderQuota | null): string | null {
  if (!q) return null;
  const parts: string[] = [];
  if (q.used != null || q.limit != null) {
    parts.push(
      `${q.used ?? 0}${q.limit != null ? ` / ${q.limit.toLocaleString()}` : ""} ${q.unit ?? ""} today`.trim() +
        (q.period ? ` (${q.period})` : ""),
    );
  }
  const p = q.provider;
  if (p) {
    if (p.error) parts.push(`provider: ${p.error}`);
    else if (p.used != null && p.limit != null)
      parts.push(`provider account: ${p.used} / ${p.limit} ${p.unit ?? ""} used${p.plan ? ` (${p.plan})` : ""}`);
    else if (p.remaining != null) parts.push(`provider account: ${p.remaining} ${p.unit ?? ""} remaining`);
  }
  return parts.length ? parts.join(" · ") : null;
}

function ProviderStatusPanel() {
  const [data, setData] = useState<ProviderStatusResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [checking, setChecking] = useState(false);
  const [open, setOpen] = useState<string | null>(null);

  const load = useCallback(async (live: boolean) => {
    if (live) setChecking(true);
    try {
      setData(await fetchProviders(live));
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not load provider status");
    } finally {
      setChecking(false);
    }
  }, []);

  useEffect(() => {
    void load(false);
  }, [load]);

  return (
    <div className="flex flex-col gap-3 rounded-md bg-surface p-4 ring-surface">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <h3 className="text-sm font-semibold">Research provider status</h3>
          <p className="text-xs text-muted">
            What each provider actually did last time it was asked, its quota or credits, and the order research uses
            them (free first).
          </p>
        </div>
        <Button size="sm" variant="outline" disabled={checking} onClick={() => void load(true)}>
          {checking ? "Checking…" : "Check usage (free)"}
        </Button>
      </div>
      {error ? <Notice tone="warn">{error}</Notice> : null}
      {!data ? (
        <p className="text-xs text-muted">Loading…</p>
      ) : (
        <>
          <p className="text-[11px] text-muted">{data.routing}</p>
          <ul className="flex flex-col">
            {data.providers.map((p) => {
              const tone = STATE_TONE[p.state] ?? "muted";
              const quota = quotaText(p.quota);
              const last = p.last_result;
              return (
                <li key={p.id} className="flex flex-col gap-1 border-b border-border py-2.5 last:border-0">
                  <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
                    <span className="w-5 text-right font-mono text-[11px] text-muted">{p.routing_position}</span>
                    <StatusDot tone={tone} label={STATE_LABEL[p.state] ?? p.state} />
                    <span className="text-sm font-medium">{p.label}</span>
                    <Badge tone={tone}>{STATE_LABEL[p.state] ?? p.state}</Badge>
                    <span className="text-[11px] text-muted">{p.cost}</span>
                    <button
                      type="button"
                      className="ml-auto text-xs text-muted underline decoration-border underline-offset-4 hover:text-accent"
                      onClick={() => setOpen(open === p.id ? null : p.id)}
                      aria-expanded={open === p.id}
                    >
                      {p.configured ? "Details" : "How to set up"}
                    </button>
                  </div>
                  <p className={`pl-8 text-xs ${tone === "danger" ? "text-danger" : "text-muted"}`}>
                    {p.message}
                    {last && last.ok === false && last.http_status ? ` (HTTP ${last.http_status})` : ""}
                    {last?.checked_at ? ` · ${when(last.checked_at)}` : ""}
                  </p>
                  {p.blocked_until ? (
                    <p className="pl-8 text-xs text-needs">Skipped until {when(p.blocked_until)} (midnight Pacific).</p>
                  ) : null}
                  {quota ? <p className="pl-8 text-[11px] text-muted">{quota}</p> : null}
                  {open === p.id ? (
                    <div className="ml-8 flex flex-col gap-1 rounded bg-surface-2 p-2 text-[11px] text-muted">
                      <span>{p.setup.steps}</span>
                      {p.setup.settings_field ? (
                        <span>
                          Save it above as <b className="text-text">{p.setup.settings_field}</b>
                          {p.setup.env ? (
                            <>
                              {" "}
                              or set <code>{p.setup.env}</code> in the server environment.
                            </>
                          ) : null}
                        </span>
                      ) : null}
                      {p.setup.docs ? (
                        <a href={p.setup.docs} target="_blank" rel="noreferrer" className="text-accent hover:underline">
                          Where to get this
                        </a>
                      ) : null}
                      {p.quota?.note ? <span>{p.quota.note}</span> : null}
                    </div>
                  ) : null}
                </li>
              );
            })}
          </ul>
        </>
      )}
    </div>
  );
}

export function AdminKeys() {
  const [data, setData] = useState<KeyStatusResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    try {
      setData(await api.adminKeys());
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not load keys");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const groups = data
    ? [...new Set(data.integrations.map((i) => i.group))].map((group) => ({
        group,
        items: data.integrations.filter((i) => i.group === group),
      }))
    : [];

  return (
    <Card>
      <div className="flex flex-col gap-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="flex flex-col gap-1">
            <h2 className="app-h3">Integration keys</h2>
            <p className="text-xs text-muted">
              Encrypted at rest. A saved key overrides <code>.env</code>; the key is never shown in
              full after saving.
            </p>
          </div>
          {data && !data.research_sources_configured && (
            <Badge tone="accent">sample feed</Badge>
          )}
        </div>

        {data && !data.research_sources_configured && (
          <Notice tone="warn">
            No research source is connected, so research is using the sample feed. Add SocialCrawl,
            YouTube or Reddit to get live trends.
          </Notice>
        )}

        <PageState loading={loading} error={error} empty={false}>
          <div className="grid gap-5">
            {groups.map(({ group, items }) => (
              <div key={group} className="flex flex-col gap-2">
                <span className="folio">{group}</span>
                <div className="grid gap-3">
                  {items.map((integration) => (
                    <KeyRow key={integration.name} integration={integration} onChanged={load} />
                  ))}
                </div>
                {group === "Research sources" ? (
                  <>
                    <ProviderStatusPanel />
                    <SocialCrawlPanel onChanged={load} />
                  </>
                ) : null}
              </div>
            ))}
          </div>
        </PageState>
      </div>
    </Card>
  );
}

export function ResearchSourceBanner() {
  const [configured, setConfigured] = useState(true);
  const [checked, setChecked] = useState(false);

  useEffect(() => {
    api
      .adminKeys()
      .then((d) => setConfigured(d.research_sources_configured))
      .catch(() => {})
      .finally(() => setChecked(true));
  }, []);

  if (!checked || configured) return null;
  return (
    <Notice tone="warn">
      Connect a source to get live trends. Research is using the sample feed until SocialCrawl,
      YouTube or Reddit is configured in{" "}
      <Link href="/admin/setup" className="underline">
        Admin → Setup
      </Link>
      .
    </Notice>
  );
}
