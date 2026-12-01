"use client";

import Link from "next/link";
import { useEffect, useState, type ReactNode } from "react";
import type { Me, Settings as SettingsData } from "@/lib/api";
import { errorMessage, researchApi, type ResearchSource } from "@/lib/research-api";
import { Settings } from "./settings";
import { Badge, Card, Skeleton } from "./ui";
import { Section, WorkHeader } from "./work";

type LinkItem = { href: string; label: string; body: string };

const LOCAL: LinkItem[] = [
  { href: "/admin/local-workers", label: "This computer", body: "Pair a device and see whether it is online." },
  { href: "/admin/models", label: "Local AI models", body: "Install, load and free the models on your device." },
];

const ADVANCED: LinkItem[] = [
  { href: "/admin/users", label: "Users", body: "Roles and password resets." },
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

function LinkGrid({ items }: { items: LinkItem[] }) {
  return (
    <ul className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
      {items.map((item) => (
        <li key={item.href}>
          <Link
            href={item.href}
            className="flex h-full flex-col gap-0.5 rounded-md bg-surface px-4 py-3 ring-surface transition hover:bg-surface-2"
          >
            <span className="text-sm font-medium">{item.label}</span>
            <span className="text-xs text-muted">{item.body}</span>
          </Link>
        </li>
      ))}
    </ul>
  );
}

function sourceTone(status: string): "success" | "danger" | "muted" {
  if (status === "available") return "success";
  if (status === "unavailable") return "danger";
  return "muted";
}

function ResearchSources() {
  const [sources, setSources] = useState<ResearchSource[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    researchApi
      .sources()
      .then((r) => setSources(r.sources ?? []))
      .catch((e) => {
        setSources([]);
        setError(errorMessage(e, "Could not load research sources"));
      });
  }, []);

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
          {sources.map((s) => (
            <li
              key={s.id}
              className="flex items-start justify-between gap-3 border-b border-border py-2.5 last:border-0"
            >
              <div className="min-w-0">
                <span className="text-sm font-medium">{s.label || s.id}</span>
                {s.status !== "available" && s.reason ? (
                  <p className="text-xs text-muted">{s.reason}</p>
                ) : null}
              </div>
              <Badge tone={sourceTone(s.status)}>{s.status}</Badge>
            </li>
          ))}
        </ul>
      </Card>
    );
  }
  return <Section title="Research sources">{body}</Section>;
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
          <LinkGrid items={LOCAL} />
        ) : (
          <Card>
            <p className="text-sm text-muted">
              Device pairing and local AI models are managed by a workspace admin.
            </p>
          </Card>
        )}
      </Section>

      <ResearchSources />

      <Section title="Account">
        <Settings user={user} initial={initial} loadError={loadError} />
      </Section>

      {admin ? (
        <Section title="Advanced">
          <LinkGrid items={ADVANCED} />
        </Section>
      ) : null}
    </div>
  );
}
