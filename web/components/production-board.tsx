"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";
import { api, type Clip, type Me, type Project, type VideoIdea } from "@/lib/api";
import { errorMessage, researchApi, type IdeaSummary } from "@/lib/research-api";
import { Badge, Card, Skeleton, useToast } from "./ui";
import { DirectorToday } from "./director";
import { IdeaRow } from "./research-feed";
import { Section, WorkHeader } from "./work";

type Loaded<T> = { data: T[] | null; error: string | null };
const PENDING = { data: null, error: null };

function useList<T>(load: () => Promise<T[]>, fallback: string): Loaded<T> {
  const [state, setState] = useState<Loaded<T>>(PENDING);
  useEffect(() => {
    let live = true;
    load()
      .then((data) => live && setState({ data, error: null }))
      .catch((e) => live && setState({ data: [], error: errorMessage(e, fallback) }));
    return () => {
      live = false;
    };
    // Loaders are static per mount.
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  return state;
}

function Block<T>({
  title,
  state,
  empty,
  more,
  children,
}: {
  title: string;
  state: Loaded<T>;
  empty: ReactNode;
  more?: { href: string; label: string };
  children: (items: T[]) => ReactNode;
}) {
  return (
    <Section
      title={title}
      count={state.data && !state.error ? state.data.length : undefined}
      action={
        more ? (
          <Link href={more.href} className="text-sm text-muted hover:text-accent">
            {more.label}
          </Link>
        ) : undefined
      }
    >
      {state.data === null ? (
        <Skeleton className="h-20" />
      ) : (
        <Card>
          {state.error ? (
            <p className="text-sm text-danger">{state.error}</p>
          ) : state.data.length === 0 ? (
            <p className="text-sm text-muted">{empty}</p>
          ) : (
            <ul className="flex flex-col">{children(state.data)}</ul>
          )}
        </Card>
      )}
    </Section>
  );
}

function Row({ href, title, meta, badge }: { href: string; title: string; meta?: string; badge?: ReactNode }) {
  return (
    <li className="flex items-start justify-between gap-3 border-b border-border py-2.5 last:border-0">
      <div className="min-w-0">
        <Link href={href} className="text-sm font-medium leading-snug hover:text-accent">
          {title}
        </Link>
        {meta ? <p className="truncate text-xs text-muted">{meta}</p> : null}
      </div>
      {badge ? <div className="shrink-0">{badge}</div> : null}
    </li>
  );
}

const EXPORTABLE: Clip["state"][] = ["approved", "posted"];

const STAGE_LABEL: Record<string, string> = {
  planned: "Planned",
  recording: "Recording",
  imported: "Footage imported",
  analyzing: "Analysing",
  clips_ready: "Clips ready",
  reviewed: "Reviewed",
  exported: "Exported",
};

export function ProductionBoard({ user }: { user: Me }) {
  const admin = user.role === "admin";
  const router = useRouter();
  const toast = useToast();
  const [starting, setStarting] = useState<string | null>(null);
  const approved = useList<IdeaSummary>(
    () => researchApi.feed({ filter: "approved", limit: 8 }).then((r) => r.items ?? []),
    "Could not load approved ideas",
  );
  const work = useList<VideoIdea>(
    () => api.myWork().then((r) => r.items ?? []),
    "Could not load your assignments",
  );
  const projects = useList<Project>(
    () => api.projects().then((r) => r.items ?? []),
    "Could not load recordings",
  );
  const clips = useList<Clip>(
    () => api.clips("?page_size=30").then((r) => r.items ?? []),
    "Could not load clips",
  );
  const [teamOpen, setTeamOpen] = useState(false);

  const recent: Loaded<Clip> = { ...clips, data: clips.data ? clips.data.slice(0, 8) : null };
  const exportsState: Loaded<Clip> = {
    ...clips,
    data: clips.data ? clips.data.filter((c) => EXPORTABLE.includes(c.state)).slice(0, 8) : null,
  };

  async function startProduction(idea: IdeaSummary) {
    setStarting(idea.id);
    try {
      const project = await api.createProjectFromIdea(idea.id);
      toast(
        project.duplicate
          ? "Opening the existing production project"
          : "Production project created",
        "success",
      );
      router.push(`/production/${project.id}`);
    } catch (e) {
      toast(errorMessage(e, "Could not start production"), "danger");
    } finally {
      setStarting(null);
    }
  }

  return (
    <div className="flex flex-col gap-6">
      <WorkHeader eyebrow="Production" title="From approved idea to export" />

      <div className="grid gap-6 lg:grid-cols-2">
        <Block
          title="Approved ideas"
          state={approved}
          empty="No approved ideas yet. Approve one in Research to start production."
          more={{ href: "/research", label: "Research" }}
        >
          {(items) => items.map((idea) => (
            <IdeaRow
              key={idea.id}
              idea={idea}
              onAction={startProduction}
              actionBusy={starting === idea.id}
              actionLabel="Start production"
            />
          ))}
        </Block>

        <Block title="Assignments" state={work} empty="Nothing is assigned to you right now.">
          {(items) =>
            items.slice(0, 8).map((idea) => (
              <Row
                key={idea.id}
                href={`/research/ideas/${idea.id}`}
                title={idea.title}
                meta={[
                  idea.due_date ? `due ${idea.due_date}` : null,
                  idea.priority ? `${idea.priority} priority` : null,
                ]
                  .filter(Boolean)
                  .join(" · ")}
                badge={
                  idea.production_status ? (
                    <Badge tone="muted">{idea.production_status.replace(/_/g, " ")}</Badge>
                  ) : null
                }
              />
            ))
          }
        </Block>

        <Block
          title="Projects"
          state={projects}
          empty="No projects yet. Create one or import a recording."
          more={{ href: "/production", label: "Refresh" }}
        >
          {(items) =>
            items.slice(0, 8).map((p) => (
              <Row
                key={p.id}
                href={`/production/${p.id}`}
                title={p.name}
                meta={[
                  STAGE_LABEL[p.stage] ?? p.stage_note,
                  p.clips ? `${p.clips.ready} of ${p.clips.total} clips ready` : null,
                ]
                  .filter(Boolean)
                  .join(" · ")}
                badge={<Badge tone="muted">{p.stage.replace(/_/g, " ")}</Badge>}
              />
            ))
          }
        </Block>

        <Block
          title="Clips"
          state={recent}
          empty="No clips yet. Upload a recording to cut the first ones."
          more={{ href: "/clips", label: "All clips" }}
        >
          {(items) =>
            items.map((c) => (
              <Row
                key={c.id}
                href={`/clips/${c.id}`}
                title={c.title || "Untitled clip"}
                meta={c.state === "failed" ? c.error ?? undefined : c.stage ?? undefined}
                badge={
                  <Badge
                    tone={
                      c.state === "failed"
                        ? "danger"
                        : c.state === "ready"
                          ? "accent"
                          : EXPORTABLE.includes(c.state)
                            ? "success"
                            : "muted"
                    }
                  >
                    {c.state}
                  </Badge>
                }
              />
            ))
          }
        </Block>

        <Block
          title="Exports"
          state={exportsState}
          empty="Approved clips appear here with their export package."
        >
          {(items) =>
            items.map((c) => (
              <Row
                key={c.id}
                href={`/export/${c.id}`}
                title={c.export_title || c.title || "Untitled clip"}
                meta="Open export package"
                badge={<Badge tone="success">{c.state}</Badge>}
              />
            ))
          }
        </Block>
      </div>

      {admin ? (
        <details
          className="rounded-md bg-surface p-4 ring-surface"
          onToggle={(e) => setTeamOpen((e.currentTarget as HTMLDetailsElement).open)}
        >
          <summary className="cursor-pointer text-sm font-medium">
            Team review, assignments and comparison
          </summary>
          {teamOpen ? (
            <div className="pt-4">
              <DirectorToday embedded />
            </div>
          ) : null}
        </details>
      ) : null}
    </div>
  );
}
