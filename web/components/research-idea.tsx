"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { api, type VideoIdea } from "@/lib/api";
import {
  RESEARCH_FEEDBACK,
  errorMessage,
  researchApi,
  type ResearchFeedback,
} from "@/lib/research-api";
import { IdeaDialog } from "./create";
import { ScriptStudio } from "./script-studio";
import { Button, Card, Notice, Skeleton } from "./ui";

/** "Research more": starts a NEW run for the idea's channel. Feedback chips are
 * optional; zero chips is a valid request. */
function ResearchMore({ channelId }: { channelId: string | null }) {
  const [picked, setPicked] = useState<ResearchFeedback[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<{ waiting: boolean } | null>(null);

  function toggle(id: ResearchFeedback) {
    setPicked((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));
  }

  async function submit() {
    if (!channelId) return;
    setBusy(true);
    setError(null);
    try {
      const r = await researchApi.startResearch(channelId, {
        more: true,
        ...(picked.length ? { feedback: picked } : {}),
      });
      setDone({ waiting: Boolean(r.waiting_for_worker) });
    } catch (e) {
      setError(errorMessage(e, "Could not start more research"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card className="flex flex-col gap-3">
      <div className="flex flex-col gap-1">
        <h2 className="text-base font-semibold">Not the right idea?</h2>
        <p className="text-xs text-muted">
          Start a new research run for this channel. Telling us why is optional.
        </p>
      </div>
      {!channelId ? (
        <p className="text-xs text-muted">
          This idea is not linked to a channel, so more research cannot be started from here.
        </p>
      ) : done ? (
        <Notice>
          {done.waiting
            ? "Research queued. It starts when your local worker is online."
            : "Research started."}{" "}
          <Link href="/" className="underline">
            Follow it on the dashboard
          </Link>
        </Notice>
      ) : (
        <>
          <div className="flex flex-wrap gap-2" role="group" aria-label="Optional feedback">
            {RESEARCH_FEEDBACK.map((f) => {
              const on = picked.includes(f.id);
              return (
                <button
                  key={f.id}
                  type="button"
                  aria-pressed={on}
                  onClick={() => toggle(f.id)}
                  className={`rounded-sm px-3 py-1.5 text-xs transition ${
                    on
                      ? "bg-accent-soft text-accent ring-1 ring-accent/30"
                      : "bg-surface-2 text-muted ring-surface hover:text-text"
                  }`}
                >
                  {f.label}
                </button>
              );
            })}
          </div>
          {error ? <Notice tone="warn">{error}</Notice> : null}
          <div>
            <Button size="sm" disabled={busy} onClick={submit}>
              {busy ? "Starting…" : "Research more"}
            </Button>
          </div>
        </>
      )}
    </Card>
  );
}

export function ResearchIdea({ id }: { id: string }) {
  const router = useRouter();
  const [idea, setIdea] = useState<VideoIdea | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setIdea(await api.idea(id));
      setError(null);
    } catch (e) {
      setError(errorMessage(e, "Could not load this idea"));
    }
  }, [id]);

  useEffect(() => {
    void load();
    // Opening the idea marks it read. A failure here never blocks the page.
    researchApi.markSeen(id).catch(() => {});
  }, [id, load]);

  return (
    <div className="mx-auto flex w-full max-w-4xl flex-col gap-6">
      <nav className="flex flex-wrap items-center gap-2 text-xs text-muted" aria-label="Breadcrumb">
        <Link href="/research" className="hover:text-text">
          Research
        </Link>
        <span aria-hidden>/</span>
        <span>Idea</span>
        {idea?.channel_id ? (
          <Link href={`/channels/${idea.channel_id}`} className="ml-auto hover:text-text">
            Open channel
          </Link>
        ) : null}
      </nav>

      {error ? (
        <Notice tone="warn">
          {error}{" "}
          <button type="button" className="underline" onClick={() => void load()}>
            Retry
          </button>
        </Notice>
      ) : !idea ? (
        <div className="flex flex-col gap-3" role="status" aria-busy="true" aria-label="Loading idea">
          <Skeleton className="h-10" />
          <Skeleton className="h-64" />
        </div>
      ) : (
        <>
          <IdeaDialog
            key={`${idea.id}:${idea.current_version}`}
            inline
            idea={idea}
            onClose={() => router.push("/research")}
            onChanged={() => void load()}
          />
          {/* Stable key: a new version reloads the script above, not the studio's
              last result. */}
          <ScriptStudio key={idea.id} ideaId={idea.id} onChanged={() => void load()} />
          <ResearchMore channelId={idea.channel_id ?? null} />
        </>
      )}
    </div>
  );
}
