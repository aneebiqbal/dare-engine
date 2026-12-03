"use client";

/**
 * The 2-3 minute channel questionnaire (Agent D).
 *
 * One question per screen, chips for choices, room for the creator's own
 * words. Every answer is saved as it is given; follow-ups appear or change
 * from earlier answers (the server decides, see api/app/channel_profile.py).
 * Once the core is answered, ONE optional model call may add two questions
 * specific to the chosen subjects; the questionnaire never waits for it.
 *
 * Props:
 *   channelId    the creator channel.
 *   onCompleted  called after "Build my strategy" queued the intelligence job.
 *   onCancel     optional "Close" button (e.g. when editing answers again).
 */
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { errorText } from "@/lib/channel-api";
import { profileApi, type ProfileQuestion, type Questionnaire, type StrategyAudit } from "@/lib/channel-profile-api";
import { Badge, Button, Card, Input, Notice, Skeleton, useToast } from "./ui";

const CORE = ["interests", "expertise", "content", "recording", "time", "languages", "goals"];

function firstOpen(q: Questionnaire, after = -1): number {
  const settled = (id: string) => (q.answers[id]?.length ?? 0) > 0 || q.skipped.includes(id);
  for (let i = after + 1; i < q.questions.length; i += 1) if (!settled(q.questions[i].id)) return i;
  return q.questions.length; // the review screen
}

export function ChannelProfileQuestionnaire({
  channelId,
  onCompleted,
  onCancel,
}: {
  channelId: string;
  onCompleted?: (audit: StrategyAudit) => void;
  onCancel?: () => void;
}) {
  const toast = useToast();
  const [q, setQ] = useState<Questionnaire | null>(null);
  const [index, setIndex] = useState(0);
  const [picked, setPicked] = useState<string[]>([]);
  const [custom, setCustom] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const asked = useRef(false);

  const load = useCallback(async () => {
    try {
      const res = await profileApi.questionnaire(channelId);
      setQ(res);
      setIndex(firstOpen(res));
      setError(null);
    } catch (e) {
      setError(errorText(e, "Could not load the questionnaire"));
    }
  }, [channelId]);

  useEffect(() => {
    void load();
  }, [load]);

  const question: ProfileQuestion | undefined = q?.questions[index];
  useEffect(() => {
    setPicked(question && q ? [...(q.answers[question.id] ?? [])] : []);
    setCustom("");
  }, [question?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  // The one optional model call, once the core is answered. Never blocks.
  const coreDone = !!q && CORE.every((id) => (q.answers[id]?.length ?? 0) > 0 || q.skipped.includes(id));
  useEffect(() => {
    if (!q || !coreDone || asked.current || q.followups.state !== "not_requested") return;
    asked.current = true;
    profileApi
      .followups(channelId)
      .then((res) => setQ((prev) => (prev ? { ...prev, questions: res.questions, followups: res.followups } : res)))
      .catch(() => undefined);
  }, [q, coreDone, channelId]);

  const followupState = q?.followups.state;
  useEffect(() => {
    if (followupState !== "queued" && followupState !== "running") return;
    const timer = setInterval(async () => {
      try {
        const res = await profileApi.questionnaire(channelId);
        setQ((prev) => (prev ? { ...prev, questions: res.questions, followups: res.followups } : res));
      } catch {
        /* the questionnaire works without it */
      }
    }, 3000);
    return () => clearInterval(timer);
  }, [followupState, channelId]);

  async function save(values: string[], skip = false) {
    if (!q || !question) return;
    setBusy(true);
    try {
      const res = await profileApi.answer(channelId, skip ? {} : { [question.id]: values }, skip ? [question.id] : []);
      const at = res.questions.findIndex((x) => x.id === question.id);
      setQ(res);
      setIndex(firstOpen(res, at));
      setError(null);
    } catch (e) {
      setError(errorText(e, "Could not save the answer"));
    } finally {
      setBusy(false);
    }
  }

  function toggle(id: string) {
    if (!question) return;
    if (!question.multi) {
      setPicked([id]);
      void save([id]);
      return;
    }
    setPicked((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));
  }

  function addCustom(event: React.FormEvent) {
    event.preventDefault();
    const text = custom.trim().slice(0, 120);
    if (!text || !question) return;
    setCustom("");
    if (!question.multi) {
      setPicked([text]);
      void save([text]);
      return;
    }
    setPicked((prev) => (prev.includes(text) ? prev : [...prev, text]));
  }

  async function finish() {
    setBusy(true);
    try {
      const res = await profileApi.complete(channelId);
      setQ(res.profile);
      toast(res.audit.limited ? res.audit.detail || "The daily limit is reached" : "Building your strategy", res.audit.limited ? "danger" : "success");
      onCompleted?.(res.audit);
    } catch (e) {
      setError(errorText(e, "Could not start the strategy"));
    } finally {
      setBusy(false);
    }
  }

  const labelOf = useMemo(() => {
    const map: Record<string, Record<string, string>> = {};
    for (const item of q?.questions ?? []) map[item.id] = Object.fromEntries(item.options.map((o) => [o.id, o.label]));
    return map;
  }, [q]);

  if (error && !q) return <Notice tone="warn">{error}</Notice>;
  if (!q) return <Skeleton className="h-64" />;
  if (!q.migrated) return <Notice tone="warn">The questionnaire needs database migration 0082.</Notice>;

  const total = q.questions.length;
  const done = q.progress.answered;
  const pct = Math.round((done / Math.max(1, total)) * 100);
  const left = Math.max(0, Math.round(q.progress.estimated_seconds_left / 60));

  return (
    <Card className="flex flex-col gap-5 p-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex flex-col gap-1">
          <h2 className="text-base font-semibold">About you and this channel</h2>
          <p className="text-xs text-muted">
            {done} of {total} answered{left ? ` · about ${left} minute${left === 1 ? "" : "s"} left` : ""}. Every answer
            is saved as you go.
          </p>
        </div>
        {onCancel ? (
          <Button size="sm" variant="ghost" onClick={onCancel}>
            Close
          </Button>
        ) : null}
      </div>
      <div className="h-1.5 w-full overflow-hidden rounded-full bg-surface-2" role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100} aria-label="Questionnaire progress">
        <div className="h-full bg-accent transition-[width] duration-300" style={{ width: `${pct}%` }} />
      </div>
      {error ? <Notice tone="warn">{error}</Notice> : null}

      {question ? (
        <div className="flex flex-col gap-4" key={question.id}>
          <div className="flex flex-col gap-1">
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-mono text-[11px] text-muted">
                {index + 1} / {total}
              </span>
              {question.source === "model_inference" ? <Badge tone="accent">Suggested by your local model</Badge> : null}
              {question.required ? <Badge>Needed</Badge> : null}
            </div>
            <h3 id={`q-${question.id}`} className="text-lg font-semibold">
              {question.prompt}
            </h3>
            {question.why ? <p className="text-xs text-muted">Asked because {question.why}.</p> : null}
            {question.hint ? <p className="text-xs text-muted">{question.hint}</p> : null}
          </div>
          <div className="flex flex-wrap gap-2" role="group" aria-labelledby={`q-${question.id}`}>
            {question.options.map((o) => {
              const on = picked.includes(o.id);
              return (
                <button
                  key={o.id}
                  type="button"
                  aria-pressed={on}
                  disabled={busy}
                  title={o.from ? `From ${o.from}` : undefined}
                  onClick={() => toggle(o.id)}
                  className={
                    on
                      ? "rounded-full bg-accent px-3 py-1.5 text-sm text-accent-ink"
                      : "rounded-full bg-surface-2 px-3 py-1.5 text-sm text-text ring-surface hover:bg-surface"
                  }
                >
                  {o.label}
                  {o.from ? <span className="ml-1 text-[10px] opacity-70">· {o.from.replace(/^your /, "")}</span> : null}
                </button>
              );
            })}
            {picked
              .filter((v) => !question.options.some((o) => o.id === v))
              .map((v) => (
                <button
                  key={v}
                  type="button"
                  aria-pressed
                  onClick={() => setPicked((prev) => prev.filter((x) => x !== v))}
                  className="rounded-full bg-accent px-3 py-1.5 text-sm text-accent-ink"
                  title="Your own words: click to remove"
                >
                  {v} ×
                </button>
              ))}
          </div>
          {question.allow_custom ? (
            <form className="flex gap-2" onSubmit={addCustom}>
              <Input
                value={custom}
                onChange={(e) => setCustom(e.target.value)}
                placeholder="Or type your own"
                aria-label={`Your own answer to: ${question.prompt}`}
                maxLength={120}
              />
              <Button type="submit" size="sm" variant="outline" disabled={!custom.trim() || busy}>
                Add
              </Button>
            </form>
          ) : null}
          <div className="flex flex-wrap justify-between gap-2">
            <Button size="sm" variant="ghost" disabled={index === 0 || busy} onClick={() => setIndex((i) => Math.max(0, i - 1))}>
              Back
            </Button>
            <div className="flex gap-2">
              {!question.required ? (
                <Button size="sm" variant="ghost" disabled={busy} onClick={() => void save([], true)}>
                  Skip
                </Button>
              ) : null}
              {question.multi ? (
                <Button size="sm" disabled={busy || !picked.length} onClick={() => void save(picked)}>
                  {busy ? "Saving…" : "Next"}
                </Button>
              ) : null}
            </div>
          </div>
        </div>
      ) : (
        <div className="flex flex-col gap-4">
          <h3 className="text-lg font-semibold">{q.complete ? "Your answers" : "That's everything"}</h3>
          <ul className="flex flex-col gap-2 text-sm">
            {q.questions.map((item, i) => {
              const values = q.answers[item.id] ?? [];
              return (
                <li key={item.id} className="flex flex-wrap items-baseline justify-between gap-2 border-b border-border/40 pb-2">
                  <span className="text-muted">{item.prompt}</span>
                  <span className="flex items-baseline gap-2">
                    <span>
                      {values.length
                        ? values.map((v) => labelOf[item.id]?.[v] ?? v).join(", ")
                        : q.skipped.includes(item.id)
                          ? "skipped"
                          : "—"}
                    </span>
                    <button type="button" className="text-xs text-accent hover:underline" onClick={() => setIndex(i)}>
                      Change
                    </button>
                  </span>
                </li>
              );
            })}
          </ul>
          {q.followups.state === "queued" || q.followups.state === "running" ? (
            <p className="text-xs text-muted">Your local model may add one or two questions about your subjects…</p>
          ) : null}
          {!q.progress.ready ? (
            <Notice tone="warn">Still needed: {q.progress.missing_required.join(", ")}.</Notice>
          ) : null}
          <div className="flex flex-wrap gap-2">
            <Button disabled={busy || !q.progress.ready} onClick={() => void finish()}>
              {busy ? "Starting…" : q.complete ? "Rebuild my strategy" : "Build my strategy"}
            </Button>
            <span className="self-center text-xs text-muted">
              Reads your answers and the channel&apos;s stored data; a new proposal never replaces an approved strategy.
            </span>
          </div>
        </div>
      )}
    </Card>
  );
}
