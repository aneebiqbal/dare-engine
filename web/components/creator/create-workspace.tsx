"use client";

/**
 * The Create workspace (Mission 032.1 §5).
 *
 * `/create` without an idea is a chooser, not the retired research console:
 * four ways in (record, import, a custom idea, or an existing discovery) plus
 * the work already underway. Every path enters the same canonical idea →
 * studio → editor lifecycle; no second project system.
 */
import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { api } from "@/lib/api";
import type { Project, VideoIdea } from "@/lib/types";
import { Button, Card, Skeleton, Status } from "@/components/ui";
import { Icon } from "@/components/icons";
import { readinessOf } from "./idea-parts";

const PATHS = [
  { id: "record", icon: "film", title: "Record something", body: "Screen, camera or both" },
  { id: "import", icon: "download", title: "Import footage", body: "Turn recordings into a video" },
  { id: "idea", icon: "spark", title: "Start with an idea", body: "Describe what you want to make" },
  { id: "discover", icon: "target", title: "Explore daily ideas", body: "Find your next video" },
] as const;

type PathId = (typeof PATHS)[number]["id"];

export function CreateWorkspace({ channelId = null }: { channelId?: string | null }) {
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const [brief, setBrief] = useState("");
  const [busy, setBusy] = useState<PathId | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [ideas, setIdeas] = useState<VideoIdea[] | null>(null);
  const [projects, setProjects] = useState<Project[] | null>(null);

  useEffect(() => {
    api.ideas().then((r) => setIdeas(r.items)).catch(() => setIdeas([]));
    api.projects().then((r) => setProjects(r.items)).catch(() => setProjects([]));
  }, []);

  async function start(path: PathId) {
    setError(null);
    if (path === "discover") {
      router.push("/");
      return;
    }
    if (path === "idea") {
      setOpen((v) => !v);
      return;
    }
    setBusy(path);
    try {
      // Spontaneous recording and import both enter the canonical idea lifecycle
      // as a draft: the studio opens on Record, where capture and import live.
      const title = path === "record" ? "New recording" : "Imported footage";
      const idea = await api.createIdea({ title, brief: title, channel_id: channelId ?? undefined });
      // Both paths land on the Record step: capture and import live there.
      router.push(`/create?idea=${idea.id}&step=Record`);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not start");
      setBusy(null);
    }
  }

  async function submitBrief() {
    const text = brief.trim();
    if (!text) return;
    setBusy("idea");
    setError(null);
    try {
      const idea = await api.createIdea({ brief: text, channel_id: channelId ?? undefined });
      router.push(`/create?idea=${idea.id}`);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not save the idea");
      setBusy(null);
    }
  }

  const continueIdeas = (ideas ?? []).slice(0, 5);

  return (
    <div className="flex flex-col gap-12">
      <div className="flex flex-col gap-3">
        <span className="folio">Create</span>
        <h1 className="app-h1 max-w-[24ch]">What are we making today?</h1>
        <p className="text-sm text-muted">Start with an idea, a recording or something you just discovered.</p>
      </div>

      <div className="grid gap-4 sm:grid-cols-2">
        {PATHS.map((p) => (
          <button
            key={p.id}
            type="button"
            onClick={() => void start(p.id)}
            disabled={busy !== null}
            className="group flex min-h-[9rem] flex-col items-start gap-3 rounded-2xl border border-border bg-surface p-5 text-left transition-colors duration-1 ease-out hover:bg-surface-2 disabled:opacity-50"
          >
            <span className="flex h-9 w-9 items-center justify-center rounded-full bg-surface-2 text-text ring-1 ring-border">
              <Icon name={p.icon} size={18} />
            </span>
            <span className="text-base font-semibold">{p.title}</span>
            <span className="text-sm text-muted">{p.body}</span>
            {busy === p.id ? <Status kind="running">Starting…</Status> : null}
          </button>
        ))}
      </div>

      {open ? (
        <Card>
          <div className="flex flex-col gap-3">
            <label htmlFor="custom-idea" className="text-sm font-semibold">
              Describe the video you want to make
            </label>
            <textarea
              id="custom-idea"
              value={brief}
              onChange={(e) => setBrief(e.target.value)}
              rows={4}
              placeholder="e.g. I want to show how I edit a photo to look like a film still, using only my phone."
              className="w-full rounded-md border border-border bg-surface-2 p-3 text-sm text-text placeholder:text-muted focus:outline-none focus:ring-1 focus:ring-accent"
            />
            <div className="flex items-center gap-3">
              <Button variant="primary" size="sm" onClick={() => void submitBrief()} disabled={busy !== null || !brief.trim()}>
                {busy === "idea" ? "Starting…" : "Start creating"}
              </Button>
              <Button variant="ghost" size="sm" onClick={() => setOpen(false)}>
                Cancel
              </Button>
            </div>
          </div>
        </Card>
      ) : null}

      {error ? <p className="text-sm text-danger">{error}</p> : null}

      <div className="flex flex-col gap-4">
        <h2 className="app-h3">Continue creating</h2>
        {ideas === null || projects === null ? (
          <Skeleton className="h-24" />
        ) : continueIdeas.length === 0 && (projects ?? []).length === 0 ? (
          <p className="text-sm text-muted">Nothing yet. Your next recording or idea will appear here.</p>
        ) : (
          <ul className="flex flex-col gap-3">
            {continueIdeas.map((i) => (
              <li key={i.id}>
                <button
                  type="button"
                  onClick={() => router.push(`/create?idea=${i.id}`)}
                  className="flex w-full items-center justify-between gap-4 rounded-xl border border-border bg-surface px-4 py-3 text-left transition-colors duration-1 ease-out hover:bg-surface-2"
                >
                  <span className="flex min-w-0 flex-col gap-1">
                    <span className="truncate text-sm font-semibold">{i.title}</span>
                    <span className="text-xs text-muted">{readinessOf(i).label}</span>
                  </span>
                  <Icon name="arrow" size={16} className="shrink-0 text-muted" />
                </button>
              </li>
            ))}
            {(projects ?? []).map((p) => (
              <li key={p.id}>
                <button
                  type="button"
                  onClick={() => router.push(p.idea_id ? `/create?idea=${p.idea_id}` : "/production")}
                  className="flex w-full items-center justify-between gap-4 rounded-xl border border-border bg-surface px-4 py-3 text-left transition-colors duration-1 ease-out hover:bg-surface-2"
                >
                  <span className="flex min-w-0 flex-col gap-1">
                    <span className="truncate text-sm font-semibold">{p.name}</span>
                    <span className="text-xs text-muted">Project · {p.stage.replace(/_/g, " ")}</span>
                  </span>
                  <Icon name="arrow" size={16} className="shrink-0 text-muted" />
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}
