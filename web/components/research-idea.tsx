"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { api, type VideoIdea } from "@/lib/api";
import { channelApi, errorText, rememberBatch, type Interest } from "@/lib/channel-api";
import {
  RESEARCH_FEEDBACK,
  errorMessage,
  researchApi,
  studioApi,
  type ResearchFeedback,
} from "@/lib/research-api";
import { IdeaDialog } from "./create";
import { ClaimReview } from "./claim-review";
import { ScriptStudio } from "./script-studio";
import { Button, Card, Notice, Skeleton, useToast } from "./ui";

/**
 * The idea's main actions, at the top of the page: "Complete script" (no
 * script yet) or "Rebuild idea" (a new version from the stored evidence) —
 * both the regenerate route, written in the background with live output in
 * Script Studio below — and "Research this topic again" (a new batch pass for
 * the channel topic this idea came from).
 */
function IdeaActions({ idea, onScript }: { idea: VideoIdea; onScript: () => void }) {
  const toast = useToast();
  const [busy, setBusy] = useState<"script" | "again" | null>(null);
  const [interest, setInterest] = useState<Interest | null | undefined>(undefined);
  const hasScript = (idea.script?.narrative?.length ?? 0) > 0;
  const closed = idea.status === "rejected" || idea.status === "archived";

  useEffect(() => {
    if (!idea.channel_id || !idea.topic_id) {
      setInterest(null);
      return;
    }
    let live = true;
    channelApi
      .interests(idea.channel_id)
      .then((r) => live && setInterest((r.items || []).find((i) => i.topic_id === idea.topic_id) ?? null))
      .catch(() => live && setInterest(null));
    return () => {
      live = false;
    };
  }, [idea.channel_id, idea.topic_id]);

  async function script() {
    if (hasScript && !window.confirm("Rebuild this idea? A new script version is written from the stored evidence; your title and hook edits are kept.")) return;
    setBusy("script");
    try {
      await studioApi.completeScript(idea.id);
      toast(hasScript ? "Rebuilding on your computer — follow it in Script Studio below" : "Writing the complete script — follow it in Script Studio below", "success");
      onScript();
    } catch (e) {
      toast(errorMessage(e, hasScript ? "Could not rebuild the idea" : "Could not write the script"), "danger");
    } finally {
      setBusy(null);
    }
  }

  async function again() {
    if (!idea.channel_id || !interest) return;
    setBusy("again");
    try {
      const res = await channelApi.researchBatch(idea.channel_id, { interest_ids: [interest.id], again: true });
      rememberBatch({ channel_id: idea.channel_id, channel_name: null, again: true, scope: "selected", runs: res.runs });
      const r = res.runs[0];
      toast(
        r?.run_id && !r.duplicate
          ? `Researching “${interest.label}” again — follow it in Activity`
          : r?.reason || "Nothing new was started",
        r?.run_id && !r.duplicate ? "success" : undefined,
      );
    } catch (e) {
      toast(errorText(e, "Could not research again"), "danger");
    } finally {
      setBusy(null);
    }
  }

  return (
    <div className="flex flex-wrap items-center gap-3 rounded-md bg-surface p-3 ring-surface">
      <Button size="sm" disabled={closed || busy !== null} onClick={() => void script()} title={closed ? "Rejected or archived ideas are not rewritten" : undefined}>
        {busy === "script" ? "Starting…" : hasScript ? "Rebuild idea" : "Complete script"}
      </Button>
      {idea.channel_id ? (
        interest ? (
          <Button size="sm" variant="outline" disabled={busy !== null} onClick={() => void again()}>
            {busy === "again" ? "Starting…" : `Research “${interest.label}” again`}
          </Button>
        ) : interest === null ? (
          <Link href={`/channels/${idea.channel_id}#topics`} className="text-xs text-muted hover:text-text">
            Research again from the channel&apos;s topics
          </Link>
        ) : null
      ) : null}
      {idea.channel_id ? (
        <Link href={`/channels/${idea.channel_id}#research`} className="ml-auto text-xs text-accent hover:underline">
          Channel research
        </Link>
      ) : null}
    </div>
  );
}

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
  const [studioKey, setStudioKey] = useState(0);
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
          <IdeaActions idea={idea} onScript={() => setStudioKey((k) => k + 1)} />
          <IdeaDialog
            key={`${idea.id}:${idea.current_version}`}
            inline
            idea={idea}
            onClose={() => router.push("/research")}
            onChanged={() => void load()}
          />
          {/* Stable key: a new version reloads the script above, not the studio's
              last result. */}
          <ScriptStudio key={`studio:${idea.id}:${studioKey}`} ideaId={idea.id} onChanged={() => void load()} />
          {idea.recommendation ? (
            idea.recommendation.state === "complete" ? (
              <Notice>Complete recommendation: every part is in place.</Notice>
            ) : (
              <Notice tone="warn">
                Incomplete recommendation. Missing:{" "}
                {idea.recommendation.missing
                  .map((m) => `${m.item.replace(/_/g, " ")} (${m.reason})`)
                  .join("; ")}
                .
              </Notice>
            )
          ) : null}
          {/* Claim-level fact check of the current version; a correction
              stores a new version, so the script above reloads. */}
          <ClaimReview
            key={`claims:${idea.id}:${idea.current_version}`}
            ideaId={idea.id}
            onChanged={() => void load()}
          />
          <ResearchMore channelId={idea.channel_id ?? null} />
        </>
      )}
    </div>
  );
}
