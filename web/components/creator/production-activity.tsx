"use client";

/**
 * Mission 023 — the Brain's real activity.
 *
 * This is not a reasoning animation. It reads the durable action rows the Brain
 * queued, the job that claims each one, and the production chain they belong to.
 * Elapsed time is measured from the row's own timestamps; a blocked action says
 * exactly what is missing instead of pretending to work.
 */
import { useCallback, useEffect, useState } from "react";
import { Button, Card, Skeleton, Status } from "@/components/ui";

type Action = {
  id: string;
  action: string;
  state: string;
  attempts: number;
  result: Record<string, unknown> | null;
  error: string | null;
  created_at: string;
  updated_at: string;
};

type Activity = {
  idea: { id: string; title: string } | null;
  state: {
    chain: Record<string, boolean>;
    next_action: { id: string; label: string; detail: string; automatic: boolean };
  } | null;
  actions: Action[];
};

const LABEL: Record<string, string> = {
  prepare_demonstration: "Preparing your demonstration",
  validate_demonstration: "Validating its behavior",
  repair_demonstration: "Repairing the demonstration",
  prepare_recording: "Preparing the recording direction",
  analyse_footage: "Analyzing your recording",
  prepare_treatment: "Preparing the treatment",
  prepare_narration: "Preparing narration",
  prepare_edit: "Preparing the professional edit",
};

function elapsed(action: Action) {
  const end = action.state === "queued" || action.state === "running"
    ? Date.now()
    : new Date(action.updated_at).getTime();
  const seconds = Math.max(0, (end - new Date(action.created_at).getTime()) / 1000);
  if (seconds < 60) return `${Math.round(seconds)}s`;
  return `${Math.floor(seconds / 60)}m ${Math.round(seconds % 60)}s`;
}

const tone = (state: string): "done" | "failed" | "queued" =>
  state === "done" ? "done" : state === "failed" || state === "blocked" ? "failed" : "queued";

export function ProductionActivity() {
  const [data, setData] = useState<Activity | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const res = await fetch("/api/execution/brain/activity", { cache: "no-store" });
      if (!res.ok) throw new Error("unavailable");
      setData((await res.json()) as Activity);
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "unavailable");
    }
  }, []);

  useEffect(() => {
    void load();
    const timer = setInterval(load, 4000);
    return () => clearInterval(timer);
  }, [load]);

  const run = async (ideaId: string) => {
    setBusy("next");
    try {
      await fetch(`/api/execution/ideas/${ideaId}/brain/next`, {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: "{}",
      });
      await load();
    } finally {
      setBusy(null);
    }
  };

  const cancel = async (actionId: string) => {
    setBusy(actionId);
    try {
      await fetch(`/api/execution/actions/${actionId}/cancel`, { method: "POST" });
      await load();
    } finally {
      setBusy(null);
    }
  };

  if (!data) return error ? <Card><p className="text-xs text-muted">{error}</p></Card> : <Skeleton className="h-40" />;
  if (!data.idea || !data.state) {
    return (
      <Card>
        <h2 className="text-sm font-semibold">What your Brain is doing</h2>
        <p className="mt-1 text-xs text-muted">
          Nothing is in production yet. Choose an idea and the Brain will prepare
          the next real step.
        </p>
      </Card>
    );
  }

  const next = data.state.next_action;
  const active = data.actions.filter((a) => a.state === "queued" || a.state === "running");
  const recent = data.actions.slice(0, 5);

  return (
    <Card>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="text-sm font-semibold">What your Brain is doing</h2>
          <p className="mt-1 text-xs text-muted">{data.idea.title}</p>
        </div>
        <Status kind={active.length ? "live" : "muted"}>
          {active.length ? `${active.length} step${active.length === 1 ? "" : "s"} running` : "Idle"}
        </Status>
      </div>

      <div className="mt-4 rounded-xl bg-surface-2 p-3">
        <p className="text-[0.65rem] uppercase tracking-[0.16em] text-muted">Next</p>
        <p className="mt-1 text-sm font-medium">{next.label}</p>
        <p className="mt-0.5 text-xs text-muted">{next.detail}</p>
        <div className="mt-3">
          {next.automatic ? (
            <Button size="sm" onClick={() => run(data.idea!.id)} disabled={busy === "next"}>
              {busy === "next" ? "Queuing…" : "Do the next step"}
            </Button>
          ) : (
            <Button size="sm" variant="outline" onClick={() => {
              window.location.href = `/research/ideas/${data.idea!.id}`;
            }}>
              Open the idea
            </Button>
          )}
        </div>
      </div>

      {recent.length ? (
        <ul className="mt-4 flex flex-col gap-2">
          {recent.map((action) => (
            <li key={action.id} className="flex flex-wrap items-center justify-between gap-2 rounded-lg px-2 py-1.5">
              <div className="min-w-0">
                <p className="text-xs font-medium">
                  {LABEL[action.action] ?? action.action}
                  {action.attempts > 1 ? ` · attempt ${action.attempts}` : ""}
                </p>
                <p className="text-[0.68rem] text-muted">
                  {action.state} · {elapsed(action)}
                  {action.error ? ` · ${action.error}` : ""}
                </p>
              </div>
              <div className="flex items-center gap-2">
                <Status kind={tone(action.state)}>{action.state}</Status>
                {action.state === "queued" || action.state === "running" ? (
                  <Button size="sm" variant="ghost" onClick={() => cancel(action.id)}
                          disabled={busy === action.id}>
                    Cancel
                  </Button>
                ) : null}
              </div>
            </li>
          ))}
        </ul>
      ) : (
        <p className="mt-4 text-xs text-muted">
          No production action has been queued yet. The Brain will prepare the
          next step when you ask it to.
        </p>
      )}
    </Card>
  );
}