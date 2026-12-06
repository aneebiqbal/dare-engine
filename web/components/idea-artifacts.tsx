"use client";

/**
 * The Ideas view's shortlist: 4–5 idea artifact cards, premise first, with
 * recording effort, an exploratory label when the evidence is thin, and
 * whether the idea is concept-ready or script-ready. The creator picks one
 * favorite (the journey's third step) or archives what they do not want, one
 * at a time or in bulk. Every field shown is read from the stored idea
 * (contract 4); a field the idea does not carry is simply not shown.
 */

import Link from "next/link";
import { useMemo, useState } from "react";
import { errorText } from "@/lib/channel-api";
import { workspaceApi, type Workspace, type WorkspaceIdea } from "@/lib/workspace-api";
import { Badge, Button, useToast } from "./ui";
import { Icon } from "./icons";
import { SelectBox, SelectionBar, StudioEmpty } from "./studio-kit";

const SHORTLIST = 5;

const EFFORT_TEXT: Record<string, string> = {
  easy: "Easy to record",
  moderate: "Moderate to record",
  hard: "Hard to record",
};
const LEGACY_EFFORT: Record<string, string> = { low: "easy", medium: "moderate", high: "hard" };

export function effortOf(i: WorkspaceIdea): { level: string; text: string; why: string | null } | null {
  const level = i.effort?.level ?? (i.production_effort ? LEGACY_EFFORT[i.production_effort.toLowerCase()] : undefined);
  if (!level || !EFFORT_TEXT[level]) return null;
  return { level, text: EFFORT_TEXT[level], why: i.effort?.why ?? null };
}

/** Script-ready when the idea says so or its script is written; concept-ready otherwise. */
export function readinessOf(i: WorkspaceIdea): "script_ready" | "concept_ready" {
  if (i.readiness) return i.readiness;
  return i.script_state === "ready" ? "script_ready" : "concept_ready";
}

/** Favorites first, then recommendations by score, then the newest candidates. */
export function shortlist(data: Workspace, n = SHORTLIST): WorkspaceIdea[] {
  const pool = [...data.ideas.recommended, ...data.ideas.candidates, ...data.ideas.approved];
  const seen = new Set<string>();
  const unique = pool.filter((i) => (seen.has(i.id) ? false : (seen.add(i.id), true)));
  const fav = new Set(data.favorites ?? []);
  return unique
    .map((i, idx) => ({ i, idx }))
    .sort((a, b) => {
      const fa = fav.has(a.i.id) ? 1 : 0;
      const fb = fav.has(b.i.id) ? 1 : 0;
      if (fa !== fb) return fb - fa;
      const ra = a.i.recommended ? 1 : 0;
      const rb = b.i.recommended ? 1 : 0;
      if (ra !== rb) return rb - ra;
      return a.idx - b.idx;
    })
    .slice(0, n)
    .map(({ i }) => ({ ...i, favorite: fav.has(i.id) }));
}

function IdeaArtifactCard({
  idea,
  n,
  selected,
  onSelect,
  onPick,
  onArchive,
  busy,
}: {
  idea: WorkspaceIdea;
  n: number;
  selected: boolean;
  onSelect: (on: boolean) => void;
  onPick: () => void;
  onArchive: () => void;
  busy: string | null;
}) {
  const [more, setMore] = useState(false);
  const effort = effortOf(idea);
  const ready = readinessOf(idea);
  const premise = idea.premise?.trim();
  const details: [string, string][] = (
    [
      ["Why watch", idea.reason_to_watch],
      ["For", idea.target_audience],
      ["The twist", idea.twist],
      ["Viewer payoff", idea.viewer_payoff],
      ["What's new", idea.original_contribution],
      ["Mechanism", idea.mechanism],
    ] as [string, string | null | undefined][]
  ).filter((d): d is [string, string] => !!d[1]);
  const headingId = `idea-${idea.id}`;
  return (
    <li
      className={`card card-interactive flex min-w-0 flex-col gap-3 p-4 sm:p-5 ${idea.favorite ? "card-selected" : ""}`}
      aria-labelledby={headingId}
    >
      <div className="flex items-start gap-2">
        <span className="mt-1.5 font-mono text-[11px] uppercase tracking-[0.16em] text-accent">
          Idea {String(n).padStart(2, "0")}
        </span>
        <span className="flex min-w-0 flex-1 flex-wrap items-center gap-1.5">
          {idea.favorite ? <Badge tone="accent">Your pick</Badge> : null}
          <Badge tone={ready === "script_ready" ? "success" : "muted"}>
            {ready === "script_ready" ? "Script ready" : "Concept ready"}
          </Badge>
          {idea.exploratory ? (
            <Badge tone="needs" title="The evidence behind this idea is thin. Treat it as a direction to test.">
              Exploratory
            </Badge>
          ) : null}
          {idea.is_new ? <Badge tone="accent">New</Badge> : null}
        </span>
        <SelectBox checked={selected} onChange={onSelect} label={`Select ${idea.title}`} />
      </div>

      <div className="flex flex-col gap-1.5">
        <h3 id={headingId} className="font-display text-[1.3rem] font-semibold leading-snug tracking-[-0.01em]">
          {premise || idea.title}
        </h3>
        {premise ? <p className="text-small text-muted">Working title: {idea.title}</p> : null}
      </div>

      {idea.reason_to_watch && !more ? <p className="text-sm leading-relaxed">{idea.reason_to_watch}</p> : null}

      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-small">
        {effort ? (
          <span className={effort.level === "easy" ? "text-success" : effort.level === "hard" ? "text-needs" : "text-text"}>
            {effort.text}
            {effort.why ? <span className="text-muted"> — {effort.why}</span> : null}
          </span>
        ) : (
          <span className="text-muted">Recording effort not assessed</span>
        )}
        {idea.open_claims ? <span className="text-needs">{idea.open_claims} claims to check</span> : null}
      </div>

      {more && details.length ? (
        <dl className="grid gap-2 rounded-md bg-surface-2 p-3 text-sm">
          {details.map(([k, v]) => (
            <div key={k} className="flex flex-col gap-0.5">
              <dt className="folio">{k}</dt>
              <dd>{v}</dd>
            </div>
          ))}
          {idea.required_resources?.length ? (
            <div className="flex flex-col gap-0.5">
              <dt className="folio">You need</dt>
              <dd>{idea.required_resources.join(", ")}</dd>
            </div>
          ) : null}
        </dl>
      ) : null}

      <div className="mt-auto flex flex-wrap items-center gap-2 pt-1">
        {idea.favorite ? (
          <Link
            href={`/research/ideas/${idea.id}`}
            className="inline-flex min-h-9 items-center rounded-md bg-accent px-3.5 text-small font-medium text-accent-ink hover:bg-accent-strong"
          >
            {ready === "script_ready" ? "Open the script" : "Get the script"}
            <span className="sr-only"> for {idea.title}</span>
          </Link>
        ) : (
          <Button size="sm" onClick={onPick} disabled={busy === `pick:${idea.id}`}>
            {busy === `pick:${idea.id}` ? "Picking…" : "Make this one"}
            <span className="sr-only"> — {idea.title}</span>
          </Button>
        )}
        <Link
          href={`/research/ideas/${idea.id}`}
          className="inline-flex min-h-9 items-center rounded-md px-3 text-small text-muted hover:bg-surface-2 hover:text-text"
        >
          Open<span className="sr-only"> {idea.title}</span>
        </Link>
        {details.length ? (
          <button
            type="button"
            className="inline-flex min-h-9 items-center rounded-md px-3 text-small text-muted hover:bg-surface-2 hover:text-text"
            aria-expanded={more}
            onClick={() => setMore((v) => !v)}
          >
            {more ? "Less" : "Why this idea"}
            <span className="sr-only"> — {idea.title}</span>
          </button>
        ) : null}
        <button
          type="button"
          className="ml-auto inline-flex h-9 w-9 items-center justify-center rounded-md text-muted hover:bg-surface-2 hover:text-text disabled:opacity-40"
          disabled={busy === `archive:${idea.id}`}
          aria-label={`Archive ${idea.title}`}
          title="Archive — kept in History, restorable"
          onClick={onArchive}
        >
          <Icon name="archive" size={15} />
        </button>
      </div>
    </li>
  );
}

export function IdeaShortlist({
  channelId,
  data,
  reload,
  onView,
}: {
  channelId: string;
  data: Workspace;
  reload: (fresh?: boolean) => Promise<void>;
  onView: (view: string) => void;
}) {
  const toast = useToast();
  const [busy, setBusy] = useState<string | null>(null);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const list = useMemo(() => shortlist(data), [data]);

  async function pick(i: WorkspaceIdea) {
    setBusy(`pick:${i.id}`);
    try {
      await workspaceApi.favorite(channelId, i.id, true);
      toast(`“${i.title}” is your pick`, "success");
      await reload(true);
    } catch (e) {
      toast(errorText(e, "Could not pick this idea"), "danger");
    } finally {
      setBusy(null);
    }
  }

  async function archive(ids: string[]) {
    if (!ids.length) return;
    const label = ids.length === 1 ? `“${list.find((x) => x.id === ids[0])?.title ?? "this idea"}”` : `${ids.length} ideas`;
    if (!window.confirm(`Archive ${label}? Archived ideas move to History and can be restored. Nothing is deleted.`)) return;
    setBusy(ids.length === 1 ? `archive:${ids[0]}` : "bulk");
    try {
      const res = await workspaceApi.archive(channelId, "idea", ids);
      setSelected(new Set());
      if (res.skipped.length) toast(`Archived ${res.done.length}; ${res.skipped.length} skipped: ${res.skipped[0].reason}`);
      else toast(`Archived ${label}. Restore it from History.`, "success");
      await reload(true);
    } catch (e) {
      toast(errorText(e, "Could not archive"), "danger");
    } finally {
      setBusy(null);
    }
  }

  if (list.length === 0) {
    return (
      <StudioEmpty
        title="No ideas yet"
        body="Choose a topic and research it. You get 4–5 video ideas, each with its premise, how hard it is to record and whether a script is ready."
        steps={["Pick a topic", "Research it (a few minutes on your computer)", "Come back here and pick your favorite"]}
        action={
          <Button size="sm" onClick={() => onView("topics")}>
            Choose a topic
          </Button>
        }
      />
    );
  }

  return (
    <div className="flex flex-col gap-3">
      <ol className="grid gap-3 lg:grid-cols-2" aria-label="Ideas to choose from">
        {list.map((i, n) => (
          <IdeaArtifactCard
            key={i.id}
            idea={i}
            n={n + 1}
            busy={busy}
            selected={selected.has(i.id)}
            onSelect={(on) =>
              setSelected((prev) => {
                const next = new Set(prev);
                if (on) next.add(i.id);
                else next.delete(i.id);
                return next;
              })
            }
            onPick={() => void pick(i)}
            onArchive={() => void archive([i.id])}
          />
        ))}
      </ol>
      <SelectionBar count={selected.size} noun="idea" onClear={() => setSelected(new Set())}>
        <Button size="sm" variant="outline" disabled={busy === "bulk"} onClick={() => void archive([...selected])}>
          {busy === "bulk" ? "Archiving…" : "Archive selected"}
        </Button>
      </SelectionBar>
    </div>
  );
}
