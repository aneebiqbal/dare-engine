"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api } from "@/lib/api";
import {
  ago,
  errorMessage,
  studioApi,
  type DeepenRun,
  type StudioAction,
  type StudioBeatResult,
  type StudioDropped,
  type StudioHook,
  type StudioHookResult,
  type StudioRun,
  type StudioStatus,
  type StudioVerifyResult,
} from "@/lib/research-api";
import { WatchAI } from "./live-output";
import { Badge, Button, Card, Input, Notice, Select } from "./ui";
import { LiveDot } from "./work";

const POLL_MS = 2000;
const DEEPEN_POLL_MS = 3000;

type Pending = StudioAction | "complete_script" | "deepen" | null;

const READINESS_TONE: Record<string, "success" | "danger" | "accent" | "needs"> = {
  READY_WITH_VERIFIED_CLAIMS: "success",
  READY_WITH_CREATOR_VERIFIED_INFORMATION: "accent",
  BLOCKED: "danger",
  NEEDS_REVALIDATION: "danger",
  NEEDS_FACT_CHECK: "needs",
};

const STATUS_LABEL: Record<string, string> = {
  SUPPORTED: "supported",
  PARTIALLY_SUPPORTED: "partly supported",
  UNSUPPORTED: "unsupported",
  DISPUTED: "disputed",
  CREATOR_VERIFICATION_REQUIRED: "needs your check",
};

function secondsLeft(run: StudioRun): number {
  return Math.max(0, Math.round(run.deadline_epoch - Date.now() / 1000));
}

/** Word-level diff (LCS). Falls back to null for very long beats. */
function wordDiff(before: string, after: string): { word: string; kind: "same" | "add" | "del" }[] | null {
  const a = before.split(/\s+/).filter(Boolean);
  const b = after.split(/\s+/).filter(Boolean);
  if (a.length * b.length > 250_000) return null;
  const dp: number[][] = Array.from({ length: a.length + 1 }, () => new Array<number>(b.length + 1).fill(0));
  for (let i = a.length - 1; i >= 0; i--) {
    for (let j = b.length - 1; j >= 0; j--) {
      dp[i][j] = a[i] === b[j] ? dp[i + 1][j + 1] + 1 : Math.max(dp[i + 1][j], dp[i][j + 1]);
    }
  }
  const out: { word: string; kind: "same" | "add" | "del" }[] = [];
  let i = 0;
  let j = 0;
  while (i < a.length && j < b.length) {
    if (a[i] === b[j]) {
      out.push({ word: a[i], kind: "same" });
      i++;
      j++;
    } else if (dp[i + 1][j] >= dp[i][j + 1]) {
      out.push({ word: a[i++], kind: "del" });
    } else {
      out.push({ word: b[j++], kind: "add" });
    }
  }
  while (i < a.length) out.push({ word: a[i++], kind: "del" });
  while (j < b.length) out.push({ word: b[j++], kind: "add" });
  return out;
}

function Dropped({ items, noun }: { items: StudioDropped[]; noun: string }) {
  if (!items.length) return null;
  return (
    <details className="text-xs text-muted">
      <summary className="cursor-pointer">
        {items.length} {noun}
        {items.length === 1 ? "" : "s"} removed because the evidence does not support {items.length === 1 ? "it" : "them"}
      </summary>
      <ul className="mt-2 flex flex-col gap-1.5">
        {items.map((d, i) => (
          <li key={i}>
            <span className="text-text line-through decoration-danger/60">{d.text}</span>
            <span className="block">{d.reason}</span>
          </li>
        ))}
      </ul>
    </details>
  );
}

function BeatResult({ result }: { result: StudioBeatResult }) {
  const diff = useMemo(() => wordDiff(result.before, result.after), [result.before, result.after]);
  return (
    <div className="flex flex-col gap-2">
      <p className="text-xs text-muted">
        Beat {result.beat_index + 1}
        {result.beat ? ` · ${result.beat}` : ""} rewritten as v{result.version} · {result.words_before} →{" "}
        {result.words_after} words{result.instruction ? ` · “${result.instruction}”` : ""}
      </p>
      {diff ? (
        <p className="rounded-md bg-surface-2 p-3 text-sm leading-relaxed">
          {diff.map((w, i) => (
            <span
              key={i}
              className={
                w.kind === "add"
                  ? "rounded-sm bg-success-soft text-success"
                  : w.kind === "del"
                    ? "text-muted line-through decoration-danger/60"
                    : ""
              }
            >
              {w.word}{" "}
            </span>
          ))}
        </p>
      ) : (
        <div className="grid gap-2 sm:grid-cols-2">
          <p className="rounded-md bg-surface-2 p-3 text-sm text-muted">{result.before}</p>
          <p className="rounded-md bg-surface-2 p-3 text-sm">{result.after}</p>
        </div>
      )}
      <Dropped items={result.dropped} noun="sentence" />
      {!result.script_complete && result.incomplete_reason ? (
        <Notice tone="warn">The script is no longer complete: {result.incomplete_reason}.</Notice>
      ) : null}
    </div>
  );
}

function VerifyResult({ result }: { result: StudioVerifyResult }) {
  return (
    <div className="flex flex-col gap-1.5 text-xs">
      <p>
        Checked {result.total} claim{result.total === 1 ? "" : "s"} against the stored evidence on v{result.version}:{" "}
        {result.changed} changed status, {result.added} new, {result.removed} no longer in the script.{" "}
        {result.blocking ? (
          <span className="text-danger">{result.blocking} still blocking approval.</span>
        ) : (
          <span className="text-success">None blocking.</span>
        )}
      </p>
      <p className="text-muted">
        {result.model_check === "done"
          ? "Your computer's model also reviewed them; a deterministic failure always wins."
          : result.model_check === "no_answer"
            ? "Your computer's model did not answer in time, so these are the deterministic checks only."
            : "No claims to send to the model."}
      </p>
    </div>
  );
}

function RunPanel({ run }: { run: StudioRun }) {
  if (run.state === "running") {
    return (
      <div className="flex flex-col gap-2 rounded-md bg-surface-2 p-3" aria-live="polite">
        <p className="flex items-center gap-2 text-xs">
          <LiveDot tone="accent" label="running" />
          <span className="font-medium text-text">{run.label}</span>
          <span className="text-muted">
            · working on your computer · {secondsLeft(run)} s left of {run.deadline_seconds} s
          </span>
        </p>
        {run.job_id ? (
          <WatchAI key={run.job_id} jobId={run.job_id} defaultOpen />
        ) : (
          <p className="text-xs text-muted">Sending the request to your paired computer…</p>
        )}
      </div>
    );
  }
  if (run.state === "failed") {
    return (
      <Notice tone="warn">
        {run.label} did not finish: {run.error ?? "no reason was recorded"}. Nothing was changed.
      </Notice>
    );
  }
  const result = run.result;
  if (!result) return null;
  return (
    <div className="flex flex-col gap-2 rounded-md bg-surface-2 p-3">
      <p className="flex items-center gap-2 text-xs">
        <LiveDot tone="success" label="done" />
        <span className="font-medium text-text">{run.label}</span>
        <span className="text-muted">· finished {ago(run.finished_at)}</span>
      </p>
      {run.action === "improve_hook" ? (
        <>
          <p className="text-xs text-muted">
            {(result as StudioHookResult).hooks.length} alternative hook
            {(result as StudioHookResult).hooks.length === 1 ? "" : "s"} saved as v{result.version}. Your current hook
            is unchanged until you pick one below.
          </p>
          <Dropped items={(result as StudioHookResult).dropped} noun="hook" />
        </>
      ) : run.action === "rewrite_beat" ? (
        <BeatResult result={result as StudioBeatResult} />
      ) : (
        <VerifyResult result={result as StudioVerifyResult} />
      )}
      {run.job_id ? <WatchAI key={run.job_id} jobId={run.job_id} /> : null}
    </div>
  );
}

export function ScriptStudio({ ideaId, onChanged }: { ideaId: string; onChanged: () => void }) {
  const [status, setStatus] = useState<StudioStatus | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState<Pending>(null);
  const [applying, setApplying] = useState<string | null>(null);
  const [beatIndex, setBeatIndex] = useState(0);
  const [instruction, setInstruction] = useState("");
  const [deepen, setDeepen] = useState<DeepenRun | null>(null);
  const [, tick] = useState(0);
  const changed = useRef(onChanged);
  changed.current = onChanged;
  const prev = useRef<{ running: boolean; startedAt: string | null; generating: boolean; deepening: boolean }>({
    running: false,
    startedAt: null,
    generating: false,
    deepening: false,
  });

  const refresh = useCallback(async () => {
    try {
      const next = await studioApi.status(ideaId);
      const before = prev.current;
      const run = next.studio;
      const finished =
        before.running && run && run.started_at === before.startedAt && run.state !== "running";
      const scriptLanded = before.generating && next.script_state !== "generating";
      prev.current = {
        ...before,
        running: run?.state === "running",
        startedAt: run?.started_at ?? null,
        generating: next.script_state === "generating",
      };
      setStatus(next);
      setLoadError(null);
      // A new version or new claims: the script above reloads.
      if ((finished && run?.state === "done") || scriptLanded) changed.current();
    } catch (e) {
      setLoadError(errorMessage(e, "Could not load Script Studio"));
    }
  }, [ideaId]);

  const refreshDeepen = useCallback(async () => {
    try {
      const { run } = await studioApi.deepenStatus(ideaId);
      const active = Boolean(run && (run.status === "queued" || run.status === "running"));
      if (prev.current.deepening && !active && run?.status === "done") changed.current();
      prev.current = { ...prev.current, deepening: active };
      setDeepen(run);
    } catch {
      /* deepen status is secondary; the action button still reports errors */
    }
  }, [ideaId]);

  useEffect(() => {
    void refresh();
    void refreshDeepen();
  }, [refresh, refreshDeepen]);

  const running = status?.studio?.state === "running";
  const generating = status?.script_state === "generating";
  const deepening = Boolean(deepen && (deepen.status === "queued" || deepen.status === "running"));

  useEffect(() => {
    // While a script is being written the page's live session owns the state;
    // polling here too would ask the same endpoint twice.
    if (generating) return;
    if (!running && !pending) return;
    const t = setInterval(() => {
      void refresh();
      tick((n) => n + 1);
    }, POLL_MS);
    return () => clearInterval(t);
  }, [running, generating, pending, refresh]);

  useEffect(() => {
    if (!deepening) return;
    const t = setInterval(() => void refreshDeepen(), DEEPEN_POLL_MS);
    return () => clearInterval(t);
  }, [deepening, refreshDeepen]);

  async function start(kind: StudioAction, call: () => Promise<{ studio: StudioRun }>) {
    // Acknowledged at once: the button says "Working…" before the request returns.
    setPending(kind);
    setError(null);
    try {
      const r = await call();
      prev.current = { ...prev.current, running: true, startedAt: r.studio.started_at };
      setStatus((s) => (s ? { ...s, studio: r.studio } : s));
    } catch (e) {
      setError(errorMessage(e, "Could not start this action"));
    } finally {
      setPending(null);
    }
  }

  async function completeScript() {
    setPending("complete_script");
    setError(null);
    try {
      await studioApi.completeScript(ideaId);
      prev.current = { ...prev.current, generating: true };
      setStatus((s) => (s ? { ...s, script_state: "generating", script_error: null } : s));
      void refresh();
    } catch (e) {
      setError(errorMessage(e, "Could not start writing the script"));
    } finally {
      setPending(null);
    }
  }

  async function applyHook(hook: string) {
    setApplying(hook);
    setError(null);
    try {
      await studioApi.applyHook(ideaId, hook);
      changed.current();
      await refresh();
    } catch (e) {
      setError(errorMessage(e, "Could not use this hook"));
    } finally {
      setApplying(null);
    }
  }

  async function startDeepen() {
    setPending("deepen");
    setError(null);
    try {
      const run = await studioApi.deepen(ideaId);
      prev.current = { ...prev.current, deepening: true };
      setDeepen(run);
    } catch (e) {
      setError(errorMessage(e, "Could not start more research"));
    } finally {
      setPending(null);
    }
  }

  async function cancelDeepen() {
    if (!deepen) return;
    try {
      setDeepen(await studioApi.cancelDeepen(ideaId, deepen.id));
    } catch (e) {
      setError(errorMessage(e, "Could not cancel the research"));
    }
  }

  if (loadError && !status) {
    return (
      <Card>
        <Notice tone="warn">
          {loadError}{" "}
          <button type="button" className="underline" onClick={() => void refresh()}>
            Retry
          </button>
        </Notice>
      </Card>
    );
  }
  if (!status) {
    return (
      <Card>
        <p className="text-xs text-muted" role="status">
          Loading Script Studio…
        </p>
      </Card>
    );
  }

  const hasScript = status.beats.length > 0;
  const locked = Boolean(pending) || running || generating;
  const beatsDone = status.checklist.find((c) => c.id === "beats")?.done ?? false;
  const alternatives: StudioHook[] = (
    status.alternative_hooks_grounding.length
      ? status.alternative_hooks_grounding
      : status.alternative_hooks.map((text) => ({ text }))
  ).filter((h) => h.text.trim() && h.text.trim() !== (status.hook ?? "").trim());
  const label = (kind: Pending, idle: string) => (pending === kind ? "Working…" : idle);
  const run = status.studio;
  const versions = [...status.versions].reverse().slice(0, 6);

  return (
    <Card className="flex flex-col gap-5">
      <div className="flex flex-col gap-5">
        <header className="flex flex-wrap items-center gap-2">
          <div className="flex flex-col gap-1">
            <span className="folio">Script Studio</span>
            <h2 className="app-h3">Finish the script, on your computer</h2>
          </div>
          <div className="ml-auto flex flex-wrap items-center gap-2">
            <Badge tone="muted">v{status.current_version}</Badge>
            <Badge tone={READINESS_TONE[status.readiness] ?? "needs"}>
              {status.readiness.replace(/_/g, " ").toLowerCase()}
            </Badge>
            {status.approved_current ? <Badge tone="success">approved</Badge> : null}
          </div>
        </header>

        <p className="text-xs text-muted">
          Each action is one bounded request to the model on your paired computer (at most{" "}
          {status.deadline_seconds} s). It only uses facts from this idea&apos;s stored evidence; anything it writes
          that the evidence does not support is removed and listed. Every change is saved as a new version.
        </p>

        {/* readiness checklist */}
        <ul className="grid gap-2 sm:grid-cols-2" aria-label="Readiness checklist">
          {status.checklist.map((item) => (
            <li key={item.id} className="flex items-start gap-2 rounded-md bg-surface-2 p-3">
              <span
                aria-hidden
                className={`mt-0.5 inline-flex h-4 w-4 shrink-0 items-center justify-center rounded-sm text-[10px] ${
                  item.done ? "bg-success-soft text-success" : "bg-needs-soft text-needs"
                }`}
              >
                {item.done ? "✓" : "!"}
              </span>
              <span className="flex min-w-0 flex-col">
                <span className="text-sm font-medium">
                  {item.label}
                  <span className="sr-only">{item.done ? " — done" : " — not done"}</span>
                </span>
                <span className="line-clamp-2 text-xs text-muted">{item.detail}</span>
              </span>
            </li>
          ))}
        </ul>

        {error ? <Notice tone="warn">{error}</Notice> : null}

        {/* complete script (the existing regenerate route) */}
        <section className="flex flex-col gap-2 border-t border-border pt-4">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="text-sm font-semibold">Complete script</h3>
            <Button size="sm" className="ml-auto" disabled={locked} onClick={() => void completeScript()}>
              {generating
                ? "Writing…"
                : label("complete_script", beatsDone ? "Write a new complete version" : "Complete script")}
            </Button>
          </div>
          <p className="text-xs text-muted">
            Writes the whole script (outline, spoken narration, production package) as a new version. Your own edits
            to the title and hook are kept. Takes a few minutes.
          </p>
          {generating ? (
            <p className="text-xs text-muted">
              Writing the complete script on your computer — the live session above shows every section as it lands.
            </p>
          ) : status.script_error ? (
            <Notice tone="warn">Last script attempt: {status.script_error}</Notice>
          ) : null}
        </section>

        {/* hook */}
        <section className="flex flex-col gap-2 border-t border-border pt-4">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="text-sm font-semibold">Hook</h3>
            <Button
              size="sm"
              variant="outline"
              className="ml-auto"
              disabled={locked || !hasScript}
              onClick={() => void start("improve_hook", () => studioApi.improveHook(ideaId))}
            >
              {label("improve_hook", "Improve hook")}
            </Button>
          </div>
          <p className="text-sm">{status.hook || <span className="text-muted">No hook yet.</span>}</p>
          {alternatives.length ? (
            <ul className="flex flex-col gap-2" aria-label="Alternative hooks">
              {alternatives.map((h) => (
                <li key={h.text} className="flex flex-wrap items-start gap-2 rounded-md bg-surface-2 p-3">
                  <span className="flex min-w-0 flex-1 flex-col gap-1">
                    <span className="text-sm">{h.text}</span>
                    <span className="font-mono text-[10px] uppercase tracking-[0.14em] text-muted">
                      {[h.approach, h.fact_ids?.length ? `uses ${h.fact_ids.join(", ")}` : "no facts asserted"]
                        .filter(Boolean)
                        .join(" · ")}
                    </span>
                  </span>
                  <Button
                    size="sm"
                    variant="outline"
                    disabled={locked || applying !== null}
                    onClick={() => void applyHook(h.text)}
                  >
                    {applying === h.text ? "Saving…" : "Use this hook"}
                  </Button>
                </li>
              ))}
            </ul>
          ) : null}
        </section>

        {/* rewrite a beat */}
        <section className="flex flex-col gap-2 border-t border-border pt-4">
          <h3 className="text-sm font-semibold">Rewrite a beat</h3>
          {hasScript ? (
            <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
              <Select
                aria-label="Beat to rewrite"
                value={String(beatIndex)}
                onChange={(e) => setBeatIndex(Number(e.target.value))}
                className="sm:max-w-64"
              >
                {status.beats.map((b) => (
                  <option key={b.index} value={String(b.index)}>
                    {b.index + 1}. {b.beat || "Beat"} ({b.words} words)
                  </option>
                ))}
              </Select>
              <Input
                aria-label="What to change (optional)"
                placeholder="What to change (optional), e.g. plainer, shorter"
                maxLength={300}
                value={instruction}
                onChange={(e) => setInstruction(e.target.value)}
              />
              <Button
                size="sm"
                variant="outline"
                disabled={locked}
                onClick={() =>
                  void start("rewrite_beat", () =>
                    studioApi.rewriteBeat(ideaId, Math.min(beatIndex, status.beats.length - 1), instruction.trim()),
                  )
                }
              >
                {label("rewrite_beat", "Rewrite beat")}
              </Button>
            </div>
          ) : (
            <p className="text-xs text-muted">There are no beats yet. Complete the script first.</p>
          )}
          {hasScript ? (
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="text-xs text-muted">Improve:</span>
              {["Humor", "Clarity", "Pacing", "Originality", "Narration"].map((c) => (
                <button
                  key={c}
                  type="button"
                  onClick={() => setInstruction(c.toLowerCase())}
                  aria-pressed={instruction === c.toLowerCase()}
                  className={`rounded-full border px-2.5 py-1 text-xs transition-colors ${
                    instruction === c.toLowerCase()
                      ? "border-text bg-hi text-hi-ink"
                      : "border-border text-muted hover:border-text hover:text-text"
                  }`}
                >
                  {c}
                </button>
              ))}
            </div>
          ) : null}
          <p className="text-xs text-muted">Only the chosen beat changes; every other beat stays exactly as it is.</p>
        </section>

        {/* claims */}
        <section className="flex flex-col gap-2 border-t border-border pt-4">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="text-sm font-semibold">Claims</h3>
            <Button
              size="sm"
              variant="outline"
              className="ml-auto"
              disabled={locked || !hasScript}
              onClick={() => void start("verify_claims", () => studioApi.verifyClaims(ideaId))}
            >
              {label("verify_claims", "Verify claims")}
            </Button>
          </div>
          <div className="flex flex-wrap gap-2">
            <Badge tone={status.claims.blocking ? "danger" : "success"}>
              {status.claims.blocking} blocking
            </Badge>
            <Badge tone="muted">{status.claims.total} total</Badge>
            {Object.entries(status.claims.by_status).map(([k, n]) => (
              <Badge key={k} tone={k === "SUPPORTED" ? "success" : k === "UNSUPPORTED" || k === "DISPUTED" ? "danger" : "needs"}>
                {n} {STATUS_LABEL[k] ?? k.toLowerCase()}
              </Badge>
            ))}
          </div>
          <p className="text-xs text-muted">
            Re-checks every factual sentence of the current script against the stored evidence. Questions, opinions
            and planned tests are not claims. Correct or recheck one claim at a time in the fact check below; an
            unsupported claim must be corrected, removed or verified before approval.
          </p>
        </section>

        {/* the running / last action */}
        {pending && pending !== "complete_script" && pending !== "deepen" ? (
          <p className="flex items-center gap-2 rounded-md bg-surface-2 p-3 text-xs" role="status">
            <LiveDot tone="accent" label="working" /> Working… sending the request to your computer.
          </p>
        ) : run ? (
          <RunPanel key={`${run.started_at}`} run={run} />
        ) : null}

        {/* research more on this idea */}
        <section className="flex flex-col gap-2 border-t border-border pt-4">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="text-sm font-semibold">Research more</h3>
            {deepening ? (
              <Button size="sm" variant="ghost" className="ml-auto" onClick={() => void cancelDeepen()}>
                Cancel
              </Button>
            ) : (
              <Button
                size="sm"
                variant="outline"
                className="ml-auto"
                disabled={Boolean(pending)}
                onClick={() => void startDeepen()}
              >
                {label("deepen", "Research this idea further")}
              </Button>
            )}
          </div>
          <p className="text-xs text-muted">
            Looks for more evidence on this idea&apos;s open questions and revises it when it finds some.
          </p>
          {deepen ? (
            <p className="flex items-center gap-2 text-xs" aria-live="polite">
              <LiveDot
                tone={deepening ? "accent" : deepen.status === "failed" ? "danger" : deepen.status === "done" ? "success" : "muted"}
                label={deepen.status}
              />
              <span className="text-text">{deepen.status}</span>
              <span className="text-muted">
                {deepen.error
                  ? `· ${deepen.error}`
                  : deepen.detail
                    ? `· ${deepen.detail}`
                    : deepen.status === "done"
                      ? `· ${deepen.added ?? 0} new source(s)${deepen.revised ? `, revised as v${deepen.version}` : ""}`
                      : ""}
              </span>
            </p>
          ) : null}
        </section>

        {/* versions + PDF */}
        <section className="flex flex-col gap-2 border-t border-border pt-4">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="text-sm font-semibold">Versions</h3>
            <a href={api.pdfUrl(ideaId)} download className="ml-auto">
              <Button size="sm" variant="outline" tabIndex={-1}>
                Download PDF
              </Button>
            </a>
          </div>
          {versions.length ? (
            <ol className="flex flex-col gap-1 text-xs">
              {versions.map((v) => (
                <li key={v.id} className="flex flex-wrap gap-2">
                  <span className="font-mono text-text">v{v.version}</span>
                  <span className="text-muted">{v.edit_note || "edit"}</span>
                  <span className="ml-auto text-muted">{ago(v.created_at)}</span>
                </li>
              ))}
            </ol>
          ) : (
            <p className="text-xs text-muted">No saved versions yet.</p>
          )}
          <p className="text-xs text-muted">Pick a version in the script above to read it. The PDF is the current version.</p>
        </section>
      </div>
    </Card>
  );
}
