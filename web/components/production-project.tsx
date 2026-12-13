"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { api, type Project } from "@/lib/api";
import { pipelinesApi } from "@/lib/dashboard-api";
import { errorMessage } from "@/lib/research-api";
import { Badge, Button, Card, Notice, PageState, Select, Skeleton, useToast } from "@/components/ui";
import { StatusBadge, type WorkStatus } from "./work";
import { ProductionPlan } from "./production-plan";
import { ProductionPackage } from "./production-package";
import { AssetWorkspace } from "./asset-workspace";
import { DraftPanel } from "./draft-panel";

// The derived execution stage is real (recordings, analysis jobs, clips,
// exports). The next action is a deterministic rule over that state, never an
// invented percentage or a timer.
const STAGE_LABEL: Record<string, string> = {
  planned: "Planned",
  recording: "Recording",
  imported: "Footage imported",
  analyzing: "Analysing",
  clips_ready: "Clips ready",
  reviewed: "Reviewed",
  exported: "Exported",
};

const NEXT: Record<string, { label: string; action: Tab }> = {
  planned: { label: "Attach footage to begin", action: "Recording" },
  recording: { label: "Attach the source recording", action: "Recording" },
  imported: { label: "Run analysis to find moments", action: "Editing" },
  analyzing: { label: "Follow the analysis", action: "Editing" },
  clips_ready: { label: "Review the qualified clips", action: "Editing" },
  reviewed: { label: "Approve a clip and export it", action: "Publish" },
  exported: { label: "Open the export package", action: "Publish" },
};

const TABS = ["Overview", "Plan", "Recording", "Visuals", "Editing", "Draft", "Publish"] as const;
type Tab = (typeof TABS)[number];

function stageStatus(stage: string): WorkStatus {
  if (stage === "exported") return "done";
  if (stage === "planned") return "idle";
  if (stage === "analyzing" || stage === "recording") return "running";
  return "needs";
}

type ProjectClip = { id: string; title: string | null; state: string; duration_seconds: number | null; export_title: string | null };
type Recording = { id: string; filename: string; duration_seconds: number };

export function ProductionProject({ projectId }: { projectId: string }) {
  const toast = useToast();
  const [project, setProject] = useState<Project | null>(null);
  const [clips, setClips] = useState<ProjectClip[] | null>(null);
  const [recordings, setRecordings] = useState<Recording[] | null>(null);
  const [pickRec, setPickRec] = useState("");
  const [busy, setBusy] = useState<"attach" | "queue" | null>(null);
  const [tab, setTab] = useState<Tab>("Overview");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    try {
      const [p, c] = await Promise.all([
        api.project(projectId),
        // Only the clips rendered from this project's recording.
        pipelinesApi.projectClips(projectId).then((r) => r.items ?? []).catch(() => []),
      ]);
      setProject(p);
      setClips(c);
      setError(null);
    } catch (e) {
      setError(errorMessage(e, "Could not load this project"));
    } finally {
      setLoading(false);
    }
  }, [projectId]);

  useEffect(() => {
    void load();
    const timer = setInterval(() => {
      // Only refresh while work is actually in flight; a finished project is
      // not polled forever.
      if (project && ["analyzing", "recording", "imported"].includes(project.stage)) void load();
    }, 5000);
    return () => clearInterval(timer);
  }, [load, project?.stage]);

  // A deep link may name the tab: /production/{id}#publish, #recording, …
  // Listen for hash changes too, so navigating between tabs by link works.
  useEffect(() => {
    function apply() {
      const want = window.location.hash.replace(/^#/, "").toLowerCase();
      const hit = TABS.find((t) => t.toLowerCase() === want);
      if (hit) setTab(hit);
    }
    apply();
    window.addEventListener("hashchange", apply);
    return () => window.removeEventListener("hashchange", apply);
  }, []);

  // The recordings that can be attached, read when the Recording tab opens.
  useEffect(() => {
    if (tab !== "Recording" || recordings !== null) return;
    pipelinesApi
      .myRecordings()
      .then((r) => setRecordings(r.items ?? []))
      .catch(() => setRecordings([]));
  }, [tab, recordings]);

  async function attach() {
    if (!pickRec) return;
    setBusy("attach");
    try {
      setProject(await api.attachProject(projectId, pickRec));
      toast("Recording attached", "success");
    } catch (e) {
      toast(errorMessage(e, "Could not attach the recording"), "danger");
    } finally {
      setBusy(null);
    }
  }

  async function analyse() {
    setBusy("queue");
    try {
      const r = await api.queueProject(projectId);
      if (r.state) setProject(r.state);
      toast("Queued for analysis on your computer", "success");
    } catch (e) {
      toast(errorMessage(e, "Could not queue the analysis"), "danger");
    } finally {
      setBusy(null);
    }
  }

  if (loading) return <Skeleton className="h-40" />;
  if (!project) {
    return (
      <PageState loading={false} error={error ?? "Project not found"} empty emptyTitle="Not found">
        <span />
      </PageState>
    );
  }

  const next = NEXT[project.stage] ?? NEXT.planned;
  const ideaId = (project as Project & { idea_id?: string | null }).idea_id ?? null;
  const ready = (clips ?? []).filter((c) => c.state === "ready" || c.state === "approved");

  return (
    <div className="flex flex-col gap-5">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="flex min-w-0 flex-col gap-1">
          <p className="text-xs text-muted">
            <Link href="/production" className="inline-flex min-h-[2.75rem] items-center hover:text-accent">Production</Link>
            {" / "}
            <span>{project.name}</span>
          </p>
          <h1 className="app-h1 truncate">
            {project.name}
          </h1>
          <p className="text-sm text-muted">
            {STAGE_LABEL[project.stage] ?? project.stage}
            {project.queue_position ? ` · queued #${project.queue_position}` : ""}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <StatusBadge status={stageStatus(project.stage)} label={STAGE_LABEL[project.stage] ?? project.stage} />
          {ideaId ? (
            <Link
              href={`/director/${ideaId}`}
              className="inline-flex min-h-[2.75rem] items-center rounded-md px-3 py-2 text-sm ring-surface hover:bg-surface-2"
            >
              Director
            </Link>
          ) : null}
          {ideaId && project.stage === "planned" ? (
            <Link
              href={`/production/teleprompter/${ideaId}`}
              className="inline-flex min-h-[2.75rem] items-center rounded-md px-3 py-2 text-sm ring-surface hover:bg-surface-2"
            >
              Teleprompter
            </Link>
          ) : null}
          <Button size="sm" onClick={() => setTab(ideaId && project.stage === "planned" ? "Plan" : next.action)}>
            {ideaId && project.stage === "planned" ? "Open the recording plan" : next.label}
          </Button>
        </div>
      </div>

      {error ? <Notice tone="warn">{error}</Notice> : null}

      <div className="flex flex-wrap gap-1 border-b border-border">
        {TABS.map((t) => (
          <button
            key={t}
            type="button"
            onClick={() => setTab(t)}
            className={`-mb-px min-h-[2.75rem] border-b-2 px-3 py-2 text-sm transition-colors ${
              tab === t
                ? "border-accent font-medium text-text"
                : "border-transparent text-muted hover:text-text"
            }`}
          >
            {t}
          </button>
        ))}
      </div>

      {tab === "Overview" ? (
        <div className="grid gap-4 lg:grid-cols-[1.5fr_1fr]">
          <Card>
            <h2 className="mb-3 text-sm font-semibold">Production progress</h2>
            <ol className="flex flex-col gap-1">
              {Object.entries(STAGE_LABEL).map(([stage, label], i) => {
                const done = i <= project.stage_index;
                return (
                  <li key={stage} className="flex items-center gap-2 text-sm">
                    <span
                      aria-hidden
                      className={`h-2 w-2 rounded-full ${done ? "bg-accent" : "bg-surface-2"}`}
                    />
                    <span className={done ? "text-text" : "text-muted"}>{label}</span>
                  </li>
                );
              })}
            </ol>
            <p className="mt-3 text-xs text-muted">
              Progress comes from real recordings, jobs, clips and exports — not a timer.
            </p>
          </Card>
          <Card>
            <h2 className="mb-3 text-sm font-semibold">Deliverables</h2>
            <ul className="flex flex-col gap-2 text-sm">
              <li className="flex justify-between"><span className="text-muted">Clips ready</span><span className="font-mono">{project.clips.ready} / {project.clips.total}</span></li>
              <li className="flex justify-between"><span className="text-muted">Reviewed</span><span className="font-mono">{project.clips.reviewed}</span></li>
              <li className="flex justify-between"><span className="text-muted">Candidates</span><span className="font-mono">{project.candidates}</span></li>
            </ul>
            {project.pipeline?.error ? (
              <p className="mt-3 text-xs text-danger">{project.pipeline.error}</p>
            ) : null}
          </Card>
        </div>
      ) : null}

      {tab === "Plan" ? (
        ideaId ? (
          <ProductionPlan ideaId={ideaId} />
        ) : (
          <Card>
            <p className="text-sm text-muted">
              This project was started from a recording, not from an idea, so there is no script to plan scenes from.
            </p>
          </Card>
        )
      ) : null}

      {tab === "Recording" ? (
        <Card>
          <h2 className="mb-2 text-sm font-semibold">Source footage</h2>
          {project.recording_id ? (
            <p className="text-sm text-muted">A recording is attached ({project.recording_id.slice(0, 8)}).</p>
          ) : (
            <div className="flex flex-col gap-2">
              <p className="text-sm text-muted">No recording attached yet. Pick one of your studio recordings.</p>
              {recordings === null ? (
                <Skeleton className="h-10" />
              ) : recordings.length === 0 ? (
                <p className="text-xs text-muted">
                  You have no studio recordings yet. Record with the teleprompter or import one from your computer,
                  then attach it here.
                </p>
              ) : (
                <div className="flex flex-wrap items-center gap-2">
                  <Select aria-label="Recording to attach" className="max-w-sm !py-2" value={pickRec} onChange={(e) => setPickRec(e.target.value)}>
                    <option value="">Choose a recording…</option>
                    {recordings.map((r) => (
                      <option key={r.id} value={r.id}>
                        {r.filename} · {Math.round(r.duration_seconds)}s
                      </option>
                    ))}
                  </Select>
                  <Button size="sm" disabled={!pickRec || busy !== null} onClick={() => void attach()}>
                    {busy === "attach" ? "Attaching…" : "Attach"}
                  </Button>
                </div>
              )}
            </div>
          )}
        </Card>
      ) : null}

      {tab === "Visuals" ? (
        ideaId ? (
          <AssetWorkspace ideaId={ideaId} />
        ) : (
          <Card>
            <p className="text-sm text-muted">
              This project was started from a recording, not from an idea, so there is no script to attach visual assets to.
            </p>
          </Card>
        )
      ) : null}

      {tab === "Editing" ? (
        <Card>
          <div className="mb-2 flex flex-wrap items-center gap-2">
            <h2 className="text-sm font-semibold">Clips from this project</h2>
            {project.recording_id && (project.stage === "imported" || project.stage === "clips_ready") && !project.queued ? (
              <Button size="sm" variant="outline" className="ml-auto" disabled={busy !== null} onClick={() => void analyse()}>
                {busy === "queue" ? "Queuing…" : project.stage === "imported" ? "Run analysis" : "Analyse again"}
              </Button>
            ) : null}
          </div>
          {project.stage === "analyzing" || project.queued ? (
            <p className="mb-2 text-xs text-muted" role="status">
              {project.pipeline
                ? `Analysis ${project.pipeline.state}: ${project.pipeline.action || project.pipeline.stage}${
                    project.pipeline.progress ? ` · ${Math.round(project.pipeline.progress)}%` : ""
                  }`
                : `Queued for analysis${project.queue_position ? ` (#${project.queue_position})` : ""}`}
              . This page refreshes every 5 s.
            </p>
          ) : null}
          {!project.recording_id ? (
            <p className="text-sm text-muted">Attach a recording on the Recording tab first.</p>
          ) : ready.length === 0 ? (
            <p className="text-sm text-muted">No qualified clips from this recording yet.</p>
          ) : (
            <ul className="flex flex-col divide-y divide-border">
              {ready.map((c) => (
                <li key={c.id} className="flex items-center justify-between gap-3 py-2">
                  <div className="min-w-0">
                    <Link href={`/clips/${c.id}`} className="truncate text-sm font-medium hover:text-accent">
                      {c.title || "Untitled clip"}
                    </Link>
                    <p className="text-xs text-muted">
                      {c.duration_seconds != null ? `${Math.round(c.duration_seconds)}s` : ""}
                      {c.state === "approved" ? " · approved" : ""}
                    </p>
                  </div>
                  <Badge tone={c.state === "approved" ? "success" : "muted"}>{c.state}</Badge>
                </li>
              ))}
            </ul>
          )}
        </Card>
      ) : null}

      {tab === "Draft" ? (
        ideaId ? (
          <DraftPanel ideaId={ideaId} />
        ) : (
          <Card>
            <p className="text-sm text-muted">
              This project was started from a recording, not from an idea, so there is no script to assemble a draft from.
            </p>
          </Card>
        )
      ) : null}

      {tab === "Publish" ? (
        <div className="flex flex-col gap-4">
          {ideaId ? <ProductionPackage ideaId={ideaId} /> : null}
          <Card>
            <h2 className="mb-2 text-sm font-semibold">Clip export packages</h2>
            {ready.length === 0 ? (
              <p className="text-sm text-muted">Approve a clip first; its export package appears here.</p>
            ) : (
              <ul className="flex flex-col divide-y divide-border">
                {ready.map((c) => (
                  <li key={c.id} className="flex items-center justify-between gap-3 py-2">
                    <span className="truncate text-sm">{c.export_title || c.title || "Untitled"}</span>
                    <Link href={`/export/${c.id}`} className="text-sm text-accent hover:underline">
                      Open package
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </div>
      ) : null}
    </div>
  );
}
