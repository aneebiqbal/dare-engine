"use client";

import Link from "next/link";
import { useEffect, useState, type ReactNode } from "react";
import packageJson from "../package.json";
import { api, type Me, type Settings as SettingsData } from "@/lib/api";
import {
  errorMessage,
  researchApi,
  type GatewayProvider,
  type ResearchSource,
  type SearxngHealth,
} from "@/lib/research-api";
import { EmailVerification, PlanUsage, PrivacyPanel, SessionsPanel } from "./account-security";
import { OrganizationSummary } from "./organization-settings";
import { Settings } from "./settings";
import { Badge, Card, Skeleton } from "./ui";
import { Section, WorkHeader } from "./work";

// The authoritative web application version (web/package.json), not a copy.
const WEB_VERSION = packageJson.version;

type SystemStatus = Awaited<ReturnType<typeof api.systemStatus>>;

type LinkItem = { href: string; label: string; body: string };

const LOCAL: LinkItem[] = [
  { href: "/settings/devices", label: "This computer", body: "Pair a device and see whether it is online." },
  { href: "/settings/pipelines", label: "Pipeline Center", body: "Real research, inference and media pipelines in use." },
  { href: "/admin/models", label: "Local AI models", body: "Install, load and free the models on your device." },
];

const ADVANCED: LinkItem[] = [
  { href: "/admin/users", label: "Users", body: "Roles and password resets." },
  { href: "/settings/organization", label: "Organizations", body: "Members, invites and shared computers." },
  { href: "/admin/invites", label: "Invites", body: "Sign-up is invite-only." },
  { href: "/admin/setup", label: "Keys and setup status", body: "Database, storage, AI and source keys." },
  { href: "/admin/platform-rules", label: "Platform rules", body: "Per-platform limits applied to ideas." },
  { href: "/admin/jobs", label: "Jobs", body: "Background work, errors and retries." },
  { href: "/admin/audit", label: "Audit", body: "Every admin action, with who and when." },
  { href: "/admin/ai", label: "AI usage", body: "Tokens and latency per AI call." },
  { href: "/admin/studio", label: "Studio", body: "Import a recording and cut clips." },
  { href: "/admin/projects", label: "Projects", body: "Recording pipelines by project." },
  { href: "/admin/calendar", label: "Calendar", body: "Schedule approved clips." },
  { href: "/admin/long-form", label: "Long-form", body: "Assemble clips into one video." },
  { href: "/admin/templates", label: "Templates", body: "Clip templates." },
];

function LinkGrid({ items, wide = false }: { items: LinkItem[]; wide?: boolean }) {
  return (
    <ul className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
      {items.map((item, i) => (
        <li key={item.href} className={wide && i === 0 ? "sm:col-span-2 lg:col-span-2" : ""}>
          <Link
            href={item.href}
            className="flex h-full flex-col gap-1 rounded-md border border-border bg-surface px-4 py-3 transition hover:bg-surface-2"
          >
            <span className="app-h3">{item.label}</span>
            <span className="text-sm text-muted">{item.body}</span>
          </Link>
        </li>
      ))}
    </ul>
  );
}

/** A divided list, not a grid of identical cards (SKILL §4). */
function LinkList({ items }: { items: LinkItem[] }) {
  return (
    <ul className="divide-y divide-border rounded-md border border-border bg-surface">
      {items.map((item) => (
        <li key={item.href}>
          <Link
            href={item.href}
            className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-0.5 px-4 py-3 transition hover:bg-surface-2"
          >
            <span className="app-h3">{item.label}</span>
            <span className="text-sm text-muted">{item.body}</span>
          </Link>
        </li>
      ))}
    </ul>
  );
}

function sourceTone(status: string): "success" | "danger" | "muted" | "accent" {
  // Coral is reserved for an error. An unavailable or paused source is not an
  // error, so it reads muted; only a failing check is coral.
  if (status === "available") return "success";
  if (status === "failing") return "danger";
  return "muted";
}

/** Extra live fields `/research/sources` adds when a source has been used. */
type SourceLive = ResearchSource & {
  last_ok?: boolean | null;
  last_checked_at?: string | null;
  last_http_status?: number | null;
  last_error?: string | null;
};

function shortTime(iso: string | null | undefined): string {
  return iso ? iso.slice(0, 16).replace("T", " ") + " UTC" : "";
}

function Diagnostics() {
  const [status, setStatus] = useState<SystemStatus | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [open, setOpen] = useState(false);

  useEffect(() => {
    if (!open) return;
    api
      .systemStatus()
      .then(setStatus)
      .catch((e) => {
        setStatus(null);
        setError(errorMessage(e, "Could not load diagnostics"));
      });
  }, [open]);

  if (!open) {
    return (
      <Section
        title="Diagnostics"
        action={
          <button
            type="button"
            className="text-xs font-medium text-accent hover:underline"
            aria-expanded={open}
            onClick={() => setOpen(true)}
          >
            Show
          </button>
        }
      >
        <p className="text-sm text-muted">
          Version, database, execution mode and worker protocol. Open this to check the technical state.
        </p>
      </Section>
    );
  }

  if (status === null && !error) {
    return (
      <Section title="Diagnostics">
        <Skeleton className="h-28" />
      </Section>
    );
  }

  const device = status?.connected_device;
  const rows: { label: string; value: string }[] = [
    { label: "Application version", value: WEB_VERSION },
    { label: "API version", value: status?.api_version || "Unknown" },
    { label: "Environment", value: status?.app_env || "Unknown" },
    {
      label: "Database identity",
      value: [status?.database, status?.database_name].filter(Boolean).join(" · ") || "Unknown",
    },
    {
      label: "Execution mode",
      value: status?.execution_mode
        ? `${status.execution_mode}${status.execution_mode_source ? ` (${status.execution_mode_source})` : ""}`
        : "Unknown",
    },
    {
      label: "Worker protocol",
      value:
        status?.job_contract_version != null
          ? String(status.job_contract_version)
          : "Unknown",
    },
    {
      label: "Deployment",
      value: status?.deployment_id || "Unknown",
    },
    {
      label: "Connected device",
      value: device
        ? `${device.name} · ${device.status}`
        : "None paired for this account",
    },
  ];

  return (
    <Section title="Diagnostics">
      <Card>
        {error ? <p className="mb-3 text-sm text-danger">{error}</p> : null}
        <dl className="grid gap-2 sm:grid-cols-2">
          {rows.map((row) => (
            <div key={row.label} className="min-w-0">
              <dt className="text-xs text-muted">{row.label}</dt>
              <dd className="truncate text-sm font-medium">{row.value}</dd>
            </div>
          ))}
        </dl>
        {status?.inference?.reason ? (
          <p className="mt-3 text-xs text-muted">
            {status.inference.ready ? "Inference ready. " : ""}
            {status.inference.reason}
            {status.inference.action ? ` ${status.inference.action}` : ""}
          </p>
        ) : null}
      </Card>
    </Section>
  );
}

function ResearchSources() {
  const [sources, setSources] = useState<ResearchSource[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [open, setOpen] = useState(false);

  useEffect(() => {
    if (!open) return;
    researchApi
      .sources()
      .then((r) => setSources(r.sources ?? []))
      .catch((e) => {
        setSources([]);
        setError(errorMessage(e, "Could not load research sources"));
      });
  }, [open]);

  let body: ReactNode;
  if (sources === null) {
    body = <Skeleton className="h-20" />;
  } else if (error) {
    body = (
      <Card>
        <p className="text-sm text-danger">{error}</p>
      </Card>
    );
  } else if (sources.length === 0) {
    body = (
      <Card>
        <p className="text-sm text-muted">No research sources are configured.</p>
      </Card>
    );
  } else {
    body = (
      <Card>
        <ul className="flex flex-col">
          {(sources as SourceLive[]).map((s) => {
            const failing = s.last_ok === false;
            return (
              <li
                key={s.id}
                className="flex items-start justify-between gap-3 border-b border-border py-2.5 last:border-0"
              >
                <div className="min-w-0">
                  <span className="text-sm font-medium">{s.label || s.id}</span>
                  {s.status !== "available" && s.reason ? (
                    <p className="text-xs text-muted">{s.reason}</p>
                  ) : null}
                  {failing && s.last_error ? (
                    <p className="text-xs text-danger">
                      Last attempt failed
                      {s.last_http_status ? ` (HTTP ${s.last_http_status})` : ""}: {s.last_error}
                      {s.last_checked_at ? ` · ${shortTime(s.last_checked_at)}` : ""}
                    </p>
                  ) : s.last_ok && s.last_checked_at ? (
                    <p className="text-xs text-muted">Last answered {shortTime(s.last_checked_at)}</p>
                  ) : null}
                </div>
                <Badge tone={failing && s.status === "available" ? "danger" : sourceTone(s.status)}>
                  {failing && s.status === "available" ? "failing" : s.status}
                </Badge>
              </li>
            );
          })}
        </ul>
      </Card>
    );
  }
  return (
    <Section
      title="Research sources"
      action={
        <button
          type="button"
          className="text-xs font-medium text-accent hover:underline"
          aria-expanded={open}
          onClick={() => setOpen((v) => !v)}
        >
          {open ? "Hide" : "Show"}
        </button>
      }
    >
      {open ? (
        body
      ) : (
        <p className="text-sm text-muted">
          Source status is checked on demand. Open this to see which research sources are available.
        </p>
      )}
    </Section>
  );
}

const CATEGORY_LABEL: Record<GatewayProvider["category"], string> = {
  LOCAL: "Local",
  KEYLESS: "Free, no key",
  FREE_QUOTA: "Free quota (key)",
  OPTIONAL_PAID: "Paid (opt-in)",
  AUTHORIZATION_REQUIRED: "Needs authorization",
};

/* The research gateway's provider registry: what each source can answer, what
   it needs, and why it is not available right now. Read-only; free first. */
function ResearchGateway({ admin }: { admin: boolean }) {
  const [providers, setProviders] = useState<GatewayProvider[] | null>(null);
  const [paid, setPaid] = useState(false);
  const [searx, setSearx] = useState<SearxngHealth | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [open, setOpen] = useState(false);

  useEffect(() => {
    if (!open) return;
    researchApi
      .gatewayProviders()
      .then((r) => {
        setProviders(r.providers ?? []);
        setPaid(Boolean(r.paid_enabled));
      })
      .catch((e) => {
        setProviders([]);
        setError(errorMessage(e, "Could not load the research gateway"));
      });
    if (admin) {
      researchApi
        .searxngHealth()
        .then(setSearx)
        .catch(() => setSearx(null));
    }
  }, [admin, open]);

  const action = (
    <button
      type="button"
      className="text-xs font-medium text-accent hover:underline"
      aria-expanded={open}
      onClick={() => setOpen((v) => !v)}
    >
      {open ? "Hide" : "Show"}
    </button>
  );

  if (!open) {
    return (
      <Section title="Research gateway" action={action}>
        <p className="text-sm text-muted">
          Which research sources are available, what each needs, and why one is off. Open this to check.
        </p>
      </Section>
    );
  }
  if (providers === null) return <Section title="Research gateway" action={action}><Skeleton className="h-20" /></Section>;
  if (error) {
    return (
      <Section title="Research gateway" action={action}>
        <Card>
          <p className="text-sm text-danger">{error}</p>
        </Card>
      </Section>
    );
  }
  const order = Object.keys(CATEGORY_LABEL) as GatewayProvider["category"][];
  const openEngines = (searx?.engines ?? []).filter((e) => e.state === "open");
  return (
    <Section title="Research gateway" action={action}>
      <Card>
        <p className="mb-3 text-xs text-muted">
          Sources are asked in this order: local first, then free sources, then free quotas.{" "}
          {paid
            ? "Paid sources are allowed, but only when a request opts in."
            : "Paid sources are switched off."}
        </p>
        {order.map((category) => {
          const rows = providers.filter((p) => p.category === category);
          if (rows.length === 0) return null;
          return (
            <div key={category} className="border-t border-border pt-2.5 first:border-0 first:pt-0">
              <p className="text-[11px] font-semibold uppercase tracking-wide text-muted">
                {CATEGORY_LABEL[category]}
              </p>
              <ul className="flex flex-col">
                {rows.map((p) => (
                  <li key={p.id} className="flex items-start justify-between gap-3 py-2">
                    <div className="min-w-0">
                      <span className="text-sm font-medium">{p.id.replaceAll("_", " ")}</span>
                      <p className="text-xs text-muted">{p.available ? p.quota : p.reason}</p>
                    </div>
                    <Badge tone={p.available ? "success" : "muted"}>
                      {p.available ? "available" : "off"}
                    </Badge>
                  </li>
                ))}
              </ul>
            </div>
          );
        })}
        {admin && searx ? (
          <div className="mt-2 border-t border-border pt-2.5">
            <p className="text-[11px] font-semibold uppercase tracking-wide text-muted">Private SearXNG</p>
            <p className="py-1.5 text-xs text-muted">
              {searx.configured
                ? `${searx.reachable ? "Reachable" : "Not reachable"}: ${searx.detail ?? ""}`
                : searx.detail}
            </p>
            {openEngines.length ? (
              <ul className="text-xs text-muted">
                {openEngines.map((e) => (
                  <li key={e.engine}>
                    {e.engine}: paused ({e.reason}); retries in {e.retry_in_seconds ?? "?"} s
                  </li>
                ))}
              </ul>
            ) : null}
          </div>
        ) : null}
      </Card>
    </Section>
  );
}

export function SettingsHub({
  user,
  initial,
  loadError,
}: {
  user: Me;
  initial: SettingsData | null;
  loadError?: boolean;
}) {
  const admin = user.role === "admin";
  return (
    <div className="flex flex-col gap-8">
      <WorkHeader eyebrow="Settings" title="Settings" />

      <Section title="This computer & local AI">
        {admin ? (
          <LinkGrid items={LOCAL} wide />
        ) : (
          // Pipeline Center reads an admin-only endpoint; creators see their
          // running work in the Activity panel instead.
          <p className="text-sm text-muted">
            Your running research and AI work is in the Activity panel on the right.
          </p>
        )}
      </Section>

      <ResearchSources />

      <ResearchGateway admin={admin} />

      <Diagnostics />

      <Section title="Account">
        <Settings user={user} initial={initial} loadError={loadError} />
      </Section>

      <Section title="Security">
        <div className="grid items-start gap-4 lg:grid-cols-2">
          <EmailVerification />
          <SessionsPanel />
        </div>
      </Section>

      <Section title="Organization and plan">
        <div className="grid items-start gap-4 lg:grid-cols-2">
          <OrganizationSummary />
          <PlanUsage />
        </div>
      </Section>

      <Section title="Privacy">
        <PrivacyPanel exportUrl={api.exportAccountUrl()} hasPassword={Boolean(user.email)} />
      </Section>

      {admin ? (
        <Section title="Advanced">
          <LinkList items={ADVANCED} />
        </Section>
      ) : null}
    </div>
  );
}
