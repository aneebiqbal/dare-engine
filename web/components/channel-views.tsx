"use client";

/**
 * The channel workspace's contextual navigation (round 4, agent H).
 *
 * Seventeen views plus History, grouped by the creator journey into five
 * stages — Plan, Discover, Create, Produce, Learn — and navigated in-page
 * (`/channels/{id}#view`), never through more sidebar items. Old hashes keep
 * working through VIEW_ALIAS.
 *
 * Also here: the data-only view bodies (recording, editing and publishing
 * queues, audience and creative-lab fallbacks) that need nothing but the
 * workspace read.
 */

import Link from "next/link";
import type { ReactNode } from "react";
import type { Workspace, WorkspaceIdea } from "@/lib/workspace-api";
import { Badge, Button } from "./ui";
import { StudioEmpty } from "./studio-kit";
import { effortOf } from "./idea-artifacts";

export const VIEWS = {
  overview: { label: "Overview", title: "Channel overview", lede: "Where this channel stands today and the one thing to do next." },
  persona: { label: "Creator persona", title: "Creator persona", lede: "Who this channel is: identity, personality, humour and boundaries. AI proposals stay proposals until you approve them." },
  strategy: { label: "Strategy", title: "Strategy", lede: "Positioning, audience and growth goals the ideas are judged against." },
  skills: { label: "Skills", title: "Skills", lede: "The steps ClipDesk runs for this channel, and how each one is doing." },
  topics: { label: "Topics", title: "Topics", lede: "What this channel makes videos about. Pick one and research it to get 4–5 ideas." },
  "topic-intel": { label: "Topic intelligence", title: "Topic intelligence", lede: "What research found for each topic: sources, evidence and how each run went." },
  audience: { label: "Audience problems", title: "Audience problems", lede: "Real problems your audience has, each with the evidence it came from." },
  competitors: { label: "Competitors", title: "Competitors", lede: "Channels you are compared with, and what they already cover." },
  "creative-lab": { label: "Creative lab", title: "Creative lab", lede: "Steer the next ideas: funnier, easier to record, more surprising." },
  ideas: { label: "Ideas", title: "Pick your next video", lede: "Read the premises, check the effort, and choose one to make." },
  script: { label: "Script studio", title: "Script studio", lede: "The spoken script in short beats, with directions for every scene." },
  recording: { label: "Recording", title: "Recording", lede: "Follow the scenes one by one and mark each take as you record it." },
  editing: { label: "Editing", title: "Editing", lede: "Import your footage, cut it and export." },
  production: { label: "Production", title: "Production", lede: "Every video of this channel from approval to export." },
  publishing: { label: "Publishing", title: "Publishing", lede: "Publish the finished video and record how it did." },
  learning: { label: "Learning", title: "Learning", lede: "What the channel has learned from your feedback and results." },
  operations: { label: "Operations", title: "Operations", lede: "Computer, queue, providers and channel health. Technical detail lives here." },
  history: { label: "History", title: "History", lede: "Archived ideas, research and topics, and older failures. Restore anything." },
} as const;

export type ViewId = keyof typeof VIEWS;

export const STAGES: { id: string; label: string; views: ViewId[] }[] = [
  { id: "plan", label: "Plan", views: ["overview", "persona", "strategy", "skills"] },
  { id: "discover", label: "Discover", views: ["topics", "topic-intel", "audience", "competitors"] },
  { id: "create", label: "Create", views: ["ideas", "creative-lab", "script"] },
  { id: "produce", label: "Produce", views: ["recording", "editing", "production", "publishing"] },
  { id: "learn", label: "Learn", views: ["learning", "operations", "history"] },
];

/** Hashes used before round 4, and short names, still open the right view. */
export const VIEW_ALIAS: Record<string, ViewId> = {
  research: "topic-intel",
  health: "operations",
  scripts: "script",
  context: "strategy",
  memory: "learning",
  ops: "operations",
  profile: "persona",
  references: "competitors",
  archive: "history",
};

export function viewOf(raw: string): ViewId {
  if (raw in VIEWS) return raw as ViewId;
  return VIEW_ALIAS[raw] ?? "overview";
}

export function stageOf(view: ViewId) {
  return STAGES.find((s) => s.views.includes(view)) ?? STAGES[0];
}

/** Two rows: the five journey stages, then the views of the current stage. */
export function ChannelViewNav({
  view,
  onView,
  badges,
}: {
  view: ViewId;
  onView: (v: ViewId) => void;
  badges: Partial<Record<ViewId, { n: number; tone: string; sr: string }>>;
}) {
  const stage = stageOf(view);
  const stageBadge = (s: (typeof STAGES)[number]) =>
    s.views.reduce((n, v) => n + (badges[v]?.n ?? 0), 0);
  return (
    <nav aria-label="Channel workspace" className="flex flex-col gap-2">
      <ul className="grid grid-cols-5 gap-1 rounded-lg bg-surface-2 p-1">
        {STAGES.map((s, n) => {
          const on = s.id === stage.id;
          const count = stageBadge(s);
          return (
            <li key={s.id} className="min-w-0">
              <button
                type="button"
                aria-current={on ? "true" : undefined}
                onClick={() => onView(s.views[0])}
                className={`flex w-full min-w-0 items-center justify-center gap-1.5 rounded-md px-1 py-2 text-[13px] transition ${
                  on ? "bg-surface font-semibold text-text shadow-elev-1" : "text-muted hover:text-text"
                }`}
              >
                <span className="hidden font-mono text-[10px] text-muted sm:inline" aria-hidden>
                  {n + 1}
                </span>
                <span className="truncate">{s.label}</span>
                {count ? (
                  <span className="h-1.5 w-1.5 shrink-0 rounded-full bg-accent" aria-hidden />
                ) : null}
              </button>
            </li>
          );
        })}
      </ul>
      <ul className="flex flex-wrap gap-1" aria-label={`${stage.label} views`}>
        {stage.views.map((v) => {
          const on = v === view;
          const b = badges[v];
          return (
            <li key={v}>
              <button
                type="button"
                aria-current={on ? "page" : undefined}
                onClick={() => onView(v)}
                className={`inline-flex min-h-9 items-center gap-1.5 rounded-full px-3.5 text-[13px] transition ${
                  on
                    ? "bg-text font-medium text-bg"
                    : "text-muted shadow-[inset_0_0_0_1px_var(--border)] hover:text-text"
                }`}
              >
                {VIEWS[v].label}
                {b ? (
                  <span className={`font-mono text-[10px] tabular-nums ${on ? "" : b.tone}`}>
                    {b.n}
                    <span className="sr-only"> {b.sr}</span>
                  </span>
                ) : null}
              </button>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}

/* --------------------------------------------------------- data views */

const RECORDING = new Set(["assigned", "preparing", "ready_to_record"]);
const EDITING = new Set(["recorded", "editing", "review_required", "changes_requested"]);
const PUBLISHING = new Set(["ready_to_publish", "published", "learning"]);

/** Every live idea the workspace loaded, once each, the favorite first. */
export function allIdeas(data: Workspace): WorkspaceIdea[] {
  const fav = new Set(data.favorites ?? []);
  const seen = new Set<string>();
  const out: WorkspaceIdea[] = [];
  for (const i of [
    ...data.ideas.approved,
    ...data.ideas.recommended,
    ...data.ideas.candidates,
    ...data.scripts.ready,
  ]) {
    if (seen.has(i.id)) continue;
    seen.add(i.id);
    out.push({ ...i, favorite: fav.has(i.id) });
  }
  return out.sort((a, b) => Number(!!b.favorite) - Number(!!a.favorite));
}

function QueueList({ items, action }: { items: WorkspaceIdea[]; action: (i: WorkspaceIdea) => ReactNode }) {
  return (
    <ul className="card flex flex-col divide-y divide-border px-4 sm:px-5">
      {items.map((i) => {
        const effort = effortOf(i);
        return (
          <li key={i.id} className="flex flex-col gap-2 py-3.5 sm:flex-row sm:items-center sm:gap-4">
            <div className="flex min-w-0 flex-1 flex-col gap-0.5">
              <span className="flex flex-wrap items-center gap-2">
                <span className="text-sm font-semibold">{i.title}</span>
                {i.favorite ? <Badge tone="accent">Your pick</Badge> : null}
                {i.production_status && i.production_status !== "idea" ? (
                  <Badge>{i.production_status.replace(/_/g, " ")}</Badge>
                ) : null}
              </span>
              {i.premise ? <span className="line-clamp-2 text-small text-muted">{i.premise}</span> : null}
              {effort ? <span className="text-xs text-muted">{effort.text}</span> : null}
            </div>
            <div className="flex shrink-0 flex-wrap items-center gap-2">{action(i)}</div>
          </li>
        );
      })}
    </ul>
  );
}

const PRIMARY_LINK =
  "inline-flex min-h-9 items-center rounded-md bg-accent px-3.5 text-small font-medium text-accent-ink hover:bg-accent-strong";
const QUIET_LINK = "inline-flex min-h-9 items-center rounded-md px-3 text-small text-muted hover:bg-surface-2 hover:text-text";

/** Scripts ready to record, the chosen idea first, each opening the prompter. */
export function RecordingQueue({ data, onView }: { data: Workspace; onView: (v: ViewId) => void }) {
  const items = allIdeas(data).filter(
    (i) => RECORDING.has(i.production_status ?? "") || (i.script_state === "ready" && (i.favorite || i.status === "approved")),
  );
  if (!items.length) {
    return (
      <StudioEmpty
        title="Nothing to record yet"
        body="Pick your favorite idea and get its script ready. It shows up here with its scenes, ready to follow take by take."
        action={
          <Button size="sm" onClick={() => onView("ideas")}>
            Pick an idea
          </Button>
        }
      />
    );
  }
  return (
    <QueueList
      items={items}
      action={(i) => (
        <>
          <Link href={`/production/teleprompter/${i.id}`} className={PRIMARY_LINK}>
            Start recording<span className="sr-only"> {i.title}</span>
          </Link>
          <Link href={`/research/ideas/${i.id}`} className={QUIET_LINK}>
            Scenes<span className="sr-only"> of {i.title}</span>
          </Link>
        </>
      )}
    />
  );
}

/** Recorded videos waiting for an edit or a review. */
export function EditingQueue({ data, onView }: { data: Workspace; onView: (v: ViewId) => void }) {
  const items = allIdeas(data).filter((i) => EDITING.has(i.production_status ?? ""));
  if (!items.length) {
    return (
      <StudioEmpty
        title="No footage to edit"
        body="When you finish recording, import your takes from the production board. The edit, the review and the export happen there."
        action={
          <>
            <Button size="sm" onClick={() => onView("recording")}>
              Go to recording
            </Button>
            <Link href="/production" className={QUIET_LINK}>
              Production board
            </Link>
          </>
        }
      />
    );
  }
  return (
    <QueueList
      items={items}
      action={(i) => (
        <>
          <Link href="/production" className={PRIMARY_LINK}>
            Open in production<span className="sr-only"> {i.title}</span>
          </Link>
          <Link href={`/research/ideas/${i.id}`} className={QUIET_LINK}>
            Details<span className="sr-only"> of {i.title}</span>
          </Link>
        </>
      )}
    />
  );
}

/** Videos ready to publish or published, with their publishing record. */
export function PublishingQueue({ data, onView }: { data: Workspace; onView: (v: ViewId) => void }) {
  const items = allIdeas(data).filter((i) => PUBLISHING.has(i.production_status ?? ""));
  if (!items.length) {
    return (
      <StudioEmpty
        title="Nothing ready to publish"
        body="A video lands here after its edit is reviewed. Publish it on your platform, then record the link here so the channel can learn from how it did."
        action={
          <Button size="sm" variant="outline" onClick={() => onView("editing")}>
            Go to editing
          </Button>
        }
      />
    );
  }
  return (
    <QueueList
      items={items}
      action={(i) => (
        <Link href={`/research/ideas/${i.id}`} className={PRIMARY_LINK}>
          {i.production_status === "ready_to_publish" ? "Publish" : "Record results"}
          <span className="sr-only"> {i.title}</span>
        </Link>
      )}
    />
  );
}

/** Until the audience problem map lands: who the stored ideas say they serve. */
export function AudienceFromIdeas({ data, onView }: { data: Workspace; onView: (v: ViewId) => void }) {
  const items = allIdeas(data).filter((i) => i.target_audience || i.reason_to_watch);
  if (!items.length) {
    return (
      <StudioEmpty
        title="No audience problems found yet"
        body="Research a topic. Problems people actually describe — frustrations, confusing features, slow tasks — are listed here with the source each one came from. If research finds none, this stays empty rather than guessing."
        action={
          <Button size="sm" onClick={() => onView("topics")}>
            Research a topic
          </Button>
        }
      />
    );
  }
  return (
    <ul className="grid gap-3 md:grid-cols-2">
      {items.slice(0, 8).map((i) => (
        <li key={i.id} className="card flex flex-col gap-1.5 p-4">
          {i.target_audience ? <span className="folio">{i.target_audience}</span> : null}
          <p className="text-sm">{i.reason_to_watch ?? i.premise}</p>
          <Link href={`/research/ideas/${i.id}`} className="text-small text-accent hover:underline">
            From “{i.title}”
          </Link>
        </li>
      ))}
    </ul>
  );
}

/** Until the skills registry lands: what runs for this channel, and where to see it. */
export function SkillsOverview({ data }: { data: Workspace | null }) {
  const steps = [
    "Find topics and evidence",
    "Invent 4–5 concepts",
    "Qualify: original, entertaining, recordable",
    "Write the spoken script in scenes",
    "Check every factual claim",
  ];
  return (
    <StudioEmpty
      title="The steps behind every idea"
      body={
        data
          ? `Each research run on this channel goes through these steps on your computer. ${data.running.runs.length ? "One is running now — follow it under Operations." : "Pipelines and their settings are under Settings."}`
          : "Each research run goes through these steps on your computer."
      }
      steps={steps}
      action={
        <Link href="/settings/pipelines" className={QUIET_LINK}>
          Pipelines and settings
        </Link>
      }
    />
  );
}
