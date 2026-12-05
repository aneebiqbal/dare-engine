"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { Figure, Figures, Go, PageHead, Unavailable } from "@/components/dash/kit";
import { ChannelAvatar, InlineError } from "@/components/dashboard-sections";
import { Icon } from "@/components/icons";
import { Button, Input, Mark, Select, Skeleton, Status, useToast } from "@/components/ui";
import { commandApi, type CommandChannel } from "@/lib/admin-command-api";
import { channelApi } from "@/lib/channel-api";
import { humanize, relativeTime } from "@/lib/dashboard-api";

type Readiness = "all" | "ready" | "setup" | "running";

const READINESS: [Readiness, string][] = [
  ["all", "All"],
  ["ready", "Research ready"],
  ["setup", "Needs setup"],
  ["running", "Researching"],
];

const CONNECTION: Record<CommandChannel["connection"], string> = {
  verified: "Verified owner",
  public: "Public channel, not verified",
  planned: "Planned channel",
};

function ChannelState({ c }: { c: CommandChannel }) {
  if (c.active_runs > 0) return <Status kind="running">Researching</Status>;
  if (c.readiness.ready) return <Status kind="done">Research ready</Status>;
  return <Status kind="preview">Needs {c.readiness.missing[0] ?? "setup"}</Status>;
}

function Fact({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex min-w-0 flex-col gap-1">
      <dt className="folio">{label}</dt>
      <dd className="text-[0.9375rem] leading-[1.45] text-text">{children}</dd>
    </div>
  );
}

function ChannelRow({
  c,
  open,
  onToggle,
  busy,
  onResearch,
}: {
  c: CommandChannel;
  open: boolean;
  onToggle: () => void;
  busy: boolean;
  onResearch: () => void;
}) {
  const panel = `channel-${c.id}`;
  const i = c.ideas;
  return (
    <li className="animate-pop">
      <button
        type="button"
        onClick={onToggle}
        aria-expanded={open}
        aria-controls={panel}
        className="flex w-full flex-wrap items-center gap-x-4 gap-y-3 py-4 text-left transition-colors duration-1 ease-out hover:bg-surface-2"
      >
        <ChannelAvatar channel={{ name: c.name, avatar_url: c.avatar_url, avatar_color: c.avatar_color }} size={40} />
        <span className="flex min-w-[10rem] flex-1 flex-col gap-1">
          <span className="app-h3 break-words">{c.name}</span>
          <span className="text-[0.8125rem] leading-[1.5] text-muted">
            {c.owner ?? "No owner"}
            {c.mine ? " (you)" : ""}
            {c.handle ? ` · ${c.handle}` : ""}
          </span>
        </span>
        <span className="hidden font-mono text-[0.72rem] uppercase tracking-[0.14em] text-muted sm:inline">
          {i.to_review} to review · {i.scripts_ready} scripts
        </span>
        <ChannelState c={c} />
        <span
          aria-hidden
          className={`shrink-0 text-muted transition-transform duration-2 ease-out ${open ? "rotate-90" : ""}`}
        >
          <Icon name="arrow" size={16} />
        </span>
      </button>

      {open ? (
        <div id={panel} className="flex flex-col gap-6 pb-8 pl-0 pt-2 sm:pl-14">
          <dl className="grid grid-cols-2 gap-x-8 gap-y-5 sm:grid-cols-3">
            <Fact label="Connection">{CONNECTION[c.connection]}</Fact>
            <Fact label="Assigned creator">{c.owner ?? "—"}</Fact>
            <Fact label="Persona · strategy">
              {c.persona_version > 0 ? `v${c.persona_version}` : "None"} ·{" "}
              {c.strategy_version > 0 ? `v${c.strategy_version} approved` : "None approved"}
            </Fact>
            <Fact label="Topics">
              {c.interests} active{c.favorites > 0 ? ` · ${c.favorites} favourite${c.favorites === 1 ? "" : "s"}` : ""}
            </Fact>
            <Fact label="Reference channels">{c.references}</Fact>
            <Fact label="Research readiness">
              {c.readiness.ready ? "Ready" : `Missing ${c.readiness.missing.join(", ")}`}
            </Fact>
            <Fact label="Last research">
              {c.last_run?.status
                ? `${humanize(c.last_run.status)}${c.last_run.at ? ` · ${relativeTime(c.last_run.at) ?? ""}` : ""}`
                : "Never run"}
            </Fact>
            <Fact label="Running now">{c.active_runs}</Fact>
            <Fact label="Ideas">
              {i.total} total · {i.to_review} to review · {i.approved} approved
            </Fact>
            <Fact label="Scripts">
              {i.scripts_ready} ready{i.scripts_pending > 0 ? ` · ${i.scripts_pending} being written` : ""}
            </Fact>
            <Fact label="In production">{i.in_production}</Fact>
            <Fact label="Published">{i.published}</Fact>
          </dl>

          <div className="flex flex-wrap items-center gap-2">
            {c.mine ? (
              <>
                <Button
                  size="sm"
                  disabled={busy || c.interests === 0}
                  onClick={onResearch}
                  title={c.interests === 0 ? "Add at least one topic first" : undefined}
                >
                  <Icon name="search" /> {busy ? "Starting…" : "Run research"}
                </Button>
                <Go href={`/channels/${c.id}`}>Open channel</Go>
              </>
            ) : null}
            <Go href={`/admin/research?channel=${c.id}`}>Research runs</Go>
            <Go href={`/admin/content?tab=ideas`}>Ideas and scripts</Go>
          </div>
          {c.mine ? (
            c.interests === 0 ? (
              <p className="text-[0.8125rem] leading-[1.5] text-muted">
                Research needs at least one active topic. Add topics from the channel page.
              </p>
            ) : null
          ) : (
            <p className="max-w-[62ch] text-[0.8125rem] leading-[1.5] text-muted">
              Owner-only: research starts from the creator&apos;s desk. You can follow, resume or cancel this
              channel&apos;s runs from Research runs. Persona and strategy text stay private to the creator; only
              their versions are shown here.
            </p>
          )}
        </div>
      ) : null}
    </li>
  );
}

export function AdminChannels(_: { initialTab?: string; initialChannel?: string }) {
  const toast = useToast();
  const [items, setItems] = useState<CommandChannel[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [q, setQ] = useState("");
  const [owner, setOwner] = useState("");
  const [ready, setReady] = useState<Readiness>("all");
  const [open, setOpen] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  const load = useCallback(() => {
    setError(null);
    commandApi
      .channels()
      .then((r) => setItems(r.items ?? []))
      .catch((e) => setError(e instanceof Error ? e.message : "Could not load channels."));
  }, []);
  useEffect(load, [load]);

  const owners = useMemo(
    () => [...new Set((items ?? []).map((c) => c.owner).filter((o): o is string => !!o))].sort(),
    [items],
  );
  const shown = useMemo(() => {
    const needle = q.trim().toLowerCase();
    return (items ?? []).filter((c) => {
      if (owner && c.owner !== owner) return false;
      if (ready === "ready" && !c.readiness.ready) return false;
      if (ready === "setup" && c.readiness.ready) return false;
      if (ready === "running" && c.active_runs === 0) return false;
      if (!needle) return true;
      return [c.name, c.handle, c.owner].some((v) => (v ?? "").toLowerCase().includes(needle));
    });
  }, [items, q, owner, ready]);

  const research = async (c: CommandChannel) => {
    setBusy(c.id);
    try {
      const r = await channelApi.researchBatch(c.id, { all: true });
      toast(
        r.started > 0
          ? `Research started on ${r.started} topic${r.started === 1 ? "" : "s"} for ${c.name}`
          : `Research is already running for ${c.name}`,
        "success",
      );
      load();
    } catch (e) {
      toast(e instanceof Error ? e.message : "Research did not start.", "danger");
    } finally {
      setBusy(null);
    }
  };

  const all = items ?? [];
  const sum = (f: (c: CommandChannel) => number) => all.reduce((n, c) => n + f(c), 0);

  return (
    <div className="flex flex-col gap-12">
      <PageHead
        index="Command center · People"
        title={
          <>
            Every channel, one <Mark>desk</Mark>
          </>
        }
        lede="Who owns each channel, whether research can run for it, and where its ideas, scripts and videos stand."
        actions={<Go href="/channels/new">New channel</Go>}
      />

      {error ? (
        <InlineError message={error} onRetry={load} />
      ) : !items ? (
        <div className="flex flex-col gap-3" role="status" aria-busy="true" aria-label="Loading channels">
          <Skeleton className="h-24" />
          <Skeleton className="h-64" />
        </div>
      ) : (
        <>
          <Figures>
            <Figure label="Channels" value={all.length} hint={`${owners.length} creator${owners.length === 1 ? "" : "s"}`} />
            <Figure
              label="Research ready"
              value={all.filter((c) => c.readiness.ready).length}
              hint="Persona, approved strategy and topics"
            />
            <Figure label="Ideas to review" value={sum((c) => c.ideas.to_review)} />
            <Figure label="Scripts ready" value={sum((c) => c.ideas.scripts_ready)} />
          </Figures>

          <section className="flex flex-col gap-5 border-t-[1.5px] border-text pt-5" aria-label="Channels">
            <div className="flex flex-wrap items-end gap-3">
              <label className="flex min-w-[12rem] flex-1 flex-col gap-2">
                <span className="folio">Search</span>
                <Input
                  type="search"
                  value={q}
                  onChange={(e) => setQ(e.target.value)}
                  placeholder="Channel, handle or creator"
                />
              </label>
              <label className="flex w-full flex-col gap-2 sm:w-56">
                <span className="folio">Creator</span>
                <Select value={owner} onChange={(e) => setOwner(e.target.value)}>
                  <option value="">Everyone</option>
                  {owners.map((o) => (
                    <option key={o} value={o}>
                      {o}
                    </option>
                  ))}
                </Select>
              </label>
            </div>
            <div role="group" aria-label="Filter by readiness" className="flex flex-wrap gap-2">
              {READINESS.map(([id, label]) => (
                <button
                  key={id}
                  type="button"
                  aria-pressed={ready === id}
                  onClick={() => setReady(id)}
                  className={`min-h-[2.75rem] rounded-full border px-4 text-[0.8125rem] font-medium transition-colors duration-1 ease-out ${
                    ready === id
                      ? "border-text bg-text text-bg"
                      : "border-border bg-transparent text-muted hover:border-text hover:text-text"
                  }`}
                >
                  {label}
                </button>
              ))}
            </div>

            <p className="folio" role="status">
              {shown.length} of {all.length} channel{all.length === 1 ? "" : "s"}
            </p>

            {all.length === 0 ? (
              <Unavailable>No channels yet. A creator adds one from Channels → New channel.</Unavailable>
            ) : shown.length === 0 ? (
              <Unavailable>No channel matches these filters.</Unavailable>
            ) : (
              <ul className="flex flex-col divide-y divide-border border-y border-border">
                {shown.map((c) => (
                  <ChannelRow
                    key={c.id}
                    c={c}
                    open={open === c.id}
                    onToggle={() => setOpen((v) => (v === c.id ? null : c.id))}
                    busy={busy === c.id}
                    onResearch={() => void research(c)}
                  />
                ))}
              </ul>
            )}
          </section>
        </>
      )}
    </div>
  );
}
