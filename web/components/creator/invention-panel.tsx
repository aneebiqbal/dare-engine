"use client";

/**
 * Assisted preparation (Mission 014 §4): what to build, exactly how it must
 * behave, and a working demonstration to try before recording.
 *
 * The package is deterministic and comes from the stored concept. "Prepare the
 * demo" writes a static, self-contained page into an isolated sandbox and opens
 * it in a new tab; generated code never runs on the server.
 */
import { useCallback, useEffect, useState } from "react";
import { executionApi, type InventionPackage } from "@/lib/execution-api";
import { Button, Card, Notice, Skeleton, useToast } from "@/components/ui";

function List({ items, ordered = false }: { items: string[]; ordered?: boolean }) {
  const Tag = ordered ? "ol" : "ul";
  return (
    <Tag className="flex flex-col gap-1.5 text-sm leading-[1.5]">
      {items.map((item, i) => (
        <li key={i} className="flex gap-2">
          <span className="folio shrink-0 text-muted">{ordered ? `${i + 1}.` : "•"}</span>
          <span dir="auto">{item}</span>
        </li>
      ))}
    </Tag>
  );
}

export function InventionPanel({ ideaId }: { ideaId: string }) {
  const toast = useToast();
  const [pkg, setPkg] = useState<InventionPackage | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [copied, setCopied] = useState(false);

  const load = useCallback(async () => {
    try {
      const res = await executionApi.invention(ideaId);
      setPkg(res.package);
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not load the preparation");
    }
  }, [ideaId]);

  useEffect(() => {
    void load();
  }, [load]);

  const prepare = async () => {
    setBusy(true);
    try {
      const res = await executionApi.prepare(ideaId);
      setPkg(res.package);
      toast("The working demo is prepared. Open it and try it before you record.", "success");
    } catch (e) {
      toast(e instanceof Error ? e.message : "Could not prepare the demo", "danger");
    } finally {
      setBusy(false);
    }
  };

  const copyPrompt = async () => {
    if (!pkg) return;
    try {
      await navigator.clipboard.writeText(pkg.coding_agent_prompt);
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch {
      toast("Copy failed — select the text and copy it manually.", "danger");
    }
  };

  if (error && !pkg) return <Notice tone="warn">{error}</Notice>;
  if (!pkg) return <Skeleton className="h-72" />;

  const demo = pkg.demo;

  return (
    <Card>
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="flex min-w-0 flex-col gap-1">
          <h2 className="text-sm font-semibold">Assisted preparation</h2>
          <p className="text-xs text-muted">
            {pkg.mechanism ? `${pkg.mechanism.label} · ` : ""}
            {pkg.face_camera === "not_needed" ? "No face camera needed" : "Face camera optional"}
          </p>
        </div>
        {demo.available ? (
          demo.preview_path ? (
            <a
              href={demo.preview_path}
              target="_blank"
              rel="noreferrer"
              className="rounded-full bg-hi px-3 py-2 text-sm font-medium text-hi-ink hover:shadow-[4px_4px_0_0_var(--text)]"
            >
              Open the working demo
            </a>
          ) : (
            <Button variant="primary" size="sm" disabled={busy} onClick={() => void prepare()}>
              {busy ? "Preparing…" : "Prepare the demo"}
            </Button>
          )
        ) : null}
      </div>

      <div className="mt-4 flex flex-col gap-5">
        <section>
          <h3 className="folio">Minimum viable invention</h3>
          <p className="mt-1 text-sm leading-[1.55]">{pkg.minimum_viable_invention}</p>
        </section>

        <section>
          <h3 className="folio">What it must do</h3>
          <div className="mt-1.5">
            <List items={pkg.functionality} />
          </div>
        </section>

        <section>
          <h3 className="folio">Simple visual design</h3>
          <p className="mt-1 text-sm leading-[1.55]">{pkg.visual_design.layout}</p>
          <div className="mt-1.5">
            <List items={pkg.visual_design.elements} />
          </div>
          <p className="mt-2 text-xs text-muted">
            Palette: {pkg.visual_design.palette} · Motion: {pkg.visual_design.motion}
          </p>
        </section>

        <section>
          <h3 className="folio">Tools</h3>
          <p className="mt-1 text-sm">{pkg.tools.join(" · ")}</p>
        </section>

        {demo.available ? (
          <section className="rounded-[var(--radius-md)] bg-surface-2 p-3">
            <h3 className="folio">{demo.label}</h3>
            <p className="mt-1 text-xs text-muted">
              {demo.prepared
                ? "Prepared in an isolated sandbox. It runs only in your browser."
                : demo.why}
            </p>
            {demo.preview_path ? (
              <a
                href={demo.preview_path}
                target="_blank"
                rel="noreferrer"
                className="mt-2 inline-block text-xs font-medium text-accent underline underline-offset-4"
              >
                Open the working demo in a new tab
              </a>
            ) : null}
          </section>
        ) : (
          <Notice tone="info">{demo.why}</Notice>
        )}

        <section>
          <h3 className="folio">Demonstration steps</h3>
          <div className="mt-1.5">
            <List items={pkg.demonstration_steps} ordered />
          </div>
        </section>

        <section>
          <h3 className="folio">Recording opportunities</h3>
          <div className="mt-1.5">
            <List items={pkg.recording_opportunities} />
          </div>
        </section>

        <section>
          <h3 className="folio">Test it before you film</h3>
          <div className="mt-1.5">
            <List items={pkg.test_procedure} ordered />
          </div>
        </section>

        <section>
          <div className="flex items-center justify-between gap-3">
            <h3 className="folio">Ready-to-paste build prompt</h3>
            <Button variant="ghost" size="sm" onClick={() => void copyPrompt()}>
              {copied ? "Copied" : "Copy"}
            </Button>
          </div>
          <pre className="mt-2 max-h-72 overflow-auto whitespace-pre-wrap rounded-[var(--radius)] bg-surface-2 p-3 font-mono text-xs leading-[1.5]">
            {pkg.coding_agent_prompt}
          </pre>
        </section>

        <p className="text-xs text-muted">{pkg.outcome}</p>
      </div>
    </Card>
  );
}
