"use client";

/**
 * The Creative Workshop (Mission 016 §6–§10).
 *
 * One surface: describe it, generate a working demonstration, preview it,
 * revise it, compare versions, approve one, then open the recording view. The
 * generated page runs only in the creator's browser behind a strict CSP.
 */
import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { executionApi, type WorkshopStatus, type WorkshopVersion } from "@/lib/execution-api";
import { Button, Card, Notice, Skeleton, Status, useToast } from "@/components/ui";

const REVISIONS = [
  { label: "Make it funnier", instruction: "Make it funnier without adding a new idea." },
  { label: "Make it simpler", instruction: "Make it simpler and faster to understand." },
  { label: "More visual", instruction: "Make the result more visual and more satisfying to watch." },
  { label: "Better ending", instruction: "Make the ending land harder." },
  { label: "More surprising", instruction: "Make the interaction more surprising." },
  { label: "Vertical", instruction: "Compose it for a vertical 9:16 phone screen." },
];

export function CreativeWorkshop({ ideaId, title }: { ideaId: string; title?: string | null }) {
  const toast = useToast();
  const [status, setStatus] = useState<WorkshopStatus | null>(null);
  const [prompt, setPrompt] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [preview, setPreview] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const next = await executionApi.workshopStatus(ideaId);
      setStatus(next);
      // The approved version is the one to show; do not make the creator press
      // Preview to see what is already approved.
      setPreview((prev) => prev ?? next.versions[0]?.preview_path ?? null);
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "The workshop could not load");
    }
  }, [ideaId]);

  useEffect(() => {
    void load();
  }, [load]);

  const generate = async (instruction?: string) => {
    setBusy(instruction ?? "generate");
    setError(null);
    try {
      const res = await executionApi.workshopGenerate(ideaId, instruction);
      setPreview(res.version.preview_path);
      toast(instruction ? "A new version is ready to preview." : "Your demonstration is ready.", "success");
      await load();
    } catch (e) {
      const message = e instanceof Error ? e.message : "Generation failed";
      setError(message);
      toast(message, "danger");
    } finally {
      setBusy(null);
    }
  };

  const approve = async (version: WorkshopVersion) => {
    setBusy(`approve:${version.id}`);
    try {
      await executionApi.workshopApprove(ideaId, version.id);
      toast("Approved. This is the version the recording view uses.", "success");
      await load();
    } catch (e) {
      toast(e instanceof Error ? e.message : "Could not approve that version", "danger");
    } finally {
      setBusy(null);
    }
  };

  const rollback = async (version: WorkshopVersion) => {
    setBusy(`rollback:${version.id}`);
    try {
      await executionApi.workshopRollback(ideaId, version.id);
      setPreview(version.preview_path);
      toast("Rolled back to this working version.", "success");
      await load();
    } catch (e) {
      toast(e instanceof Error ? e.message : "Could not roll back", "danger");
    } finally {
      setBusy(null);
    }
  };

  if (error && !status) return <Notice tone="warn">{error}</Notice>;
  if (!status) return <Skeleton className="h-72" />;

  const approved = status.versions.find((v) => v.approved) ?? null;

  return (
    <div className="flex flex-col gap-6">
      <Card>
        <h2 className="text-sm font-semibold">Creative Workshop</h2>
        <p className="mt-1 text-xs text-muted">
          Describe something interesting. The workshop builds a working demonstration you can
          preview and revise — no code, no copying into another tool.
        </p>
        <Link href={`/studio/${ideaId}`} className="mt-2 inline-block text-xs font-medium text-accent underline underline-offset-4">
          Open the full studio →
        </Link>
        <label className="mt-3 flex flex-col gap-1.5">
          <span className="folio">What should it do?</span>
          <textarea
            value={prompt}
            onChange={(e) => setPrompt(e.target.value)}
            placeholder={title ? `e.g. ${title}` : "e.g. a slot machine that refuses to pay out"}
            rows={3}
            className="w-full rounded-[var(--radius)] bg-surface-2 p-3 text-[0.9375rem] leading-[1.5] outline-none ring-1 ring-border focus:ring-2"
          />
        </label>
        <div className="mt-3 flex flex-wrap items-center gap-2">
          <Button variant="primary" size="sm" disabled={busy !== null} onClick={() => void generate()}>
            {busy === "generate" ? "Building…" : "Create the demonstration"}
          </Button>
          {approved ? (
            <Link href={`/record/${ideaId}`} className="rounded-full bg-hi px-4 py-2 text-sm font-medium text-hi-ink">
              Start recording
            </Link>
          ) : null}
        </div>
        {error ? <p className="mt-2 text-xs text-danger">{error}</p> : null}
      </Card>

      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
        <Card>
          <h3 className="text-sm font-semibold">Preview</h3>
          {preview ? (
            <div className="mt-3 overflow-auto rounded-[var(--radius)] border border-border bg-black">
              <iframe
                key={preview}
                src={preview}
                title="Demonstration preview"
                className="h-[560px] w-full"
                sandbox="allow-scripts"
              />
            </div>
          ) : (
            <p className="mt-3 text-xs text-muted">
              Nothing to preview yet. Create a demonstration, then interact with it here.
            </p>
          )}
          <div className="mt-3 flex flex-wrap gap-1.5">
            {REVISIONS.map((r) => (
              <button
                key={r.label}
                type="button"
                disabled={busy !== null}
                onClick={() => void generate(r.instruction)}
                className="min-h-[2.5rem] rounded-full border-[1.5px] border-text px-3 text-xs font-medium hover:bg-surface-2 disabled:opacity-50"
              >
                {busy === r.instruction ? "Revising…" : r.label}
              </button>
            ))}
          </div>
        </Card>

        <Card>
          <h3 className="text-sm font-semibold">Versions</h3>
          {status.versions.length === 0 ? (
            <p className="mt-3 text-xs text-muted">No versions yet.</p>
          ) : (
            <ul className="mt-3 flex flex-col divide-y divide-border">
              {status.versions.map((v, i) => (
                <li key={v.id} className="flex flex-wrap items-center gap-2 py-2.5">
                  <Status kind={v.approved ? "done" : "preview"}>
                    {v.approved ? "Approved" : `v${status.versions.length - i}`}
                  </Status>
                  <span className="min-w-0 flex-1 truncate text-xs text-muted">
                    {v.kind === "revise"
                      ? v.instruction
                      : v.kind === "repair"
                        ? "Repair — the contract’s payoff element"
                        : "First build"}
                  </span>
                  <Button variant="ghost" size="sm" onClick={() => setPreview(v.preview_path)}>
                    Preview
                  </Button>
                  {!v.approved && approved ? (
                    <Button variant="outline" size="sm" disabled={busy !== null}
                            onClick={() => void rollback(v)}>
                      {busy === `rollback:${v.id}` ? "Rolling back…" : "Rollback"}
                    </Button>
                  ) : null}
                  {!v.approved && !approved ? (
                    <Button variant="outline" size="sm" disabled={busy !== null}
                            onClick={() => void approve(v)}>
                      Approve
                    </Button>
                  ) : null}
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>

      {status.outcome_contract ? (
        <Card>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-sm font-semibold">Outcome contract</h3>
            <Status kind={status.certification?.ok ? "done" : "preview"}>
              {status.certification?.ok ? "Certified in a real browser" : "Not certified yet"}
            </Status>
          </div>
          <p className="mt-1 text-xs text-muted">
            What this demonstration must actually do — not just what markup it contains.
          </p>
          <dl className="mt-3 grid gap-2 text-xs sm:grid-cols-2">
            <div>
              <dt className="folio">Payoff</dt>
              <dd className="mt-0.5 text-text">{status.outcome_contract.payoff}</dd>
            </div>
            <div>
              <dt className="folio">Stop</dt>
              <dd className="mt-0.5 text-text">{status.outcome_contract.stop}</dd>
            </div>
            <div>
              <dt className="folio">Reset</dt>
              <dd className="mt-0.5 text-text">{status.outcome_contract.reset}</dd>
            </div>
            <div>
              <dt className="folio">Progression</dt>
              <dd className="mt-0.5 text-text">{status.outcome_contract.progression}</dd>
            </div>
          </dl>
        </Card>
      ) : null}
    </div>
  );
}
