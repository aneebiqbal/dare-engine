"use client";

/**
 * The idea shelf, in plain collections (Mission 014 §9).
 *
 * Make today · Needs simplification · Future projects · Similar ideas ·
 * Already explored. Read-only: nothing is deleted or archived, and simplifying
 * an idea creates a new filmable version while the original stays untouched.
 */
import { useCallback, useEffect, useState } from "react";
import { executionApi, type Shelf } from "@/lib/execution-api";
import { Button, Card, Notice, Skeleton, Status, useToast } from "@/components/ui";
import { Ledger, LedgerRow } from "@/components/dash/kit";

export function ShelfAudit({ channelId }: { channelId: string }) {
  const toast = useToast();
  const [shelf, setShelf] = useState<Shelf | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setShelf(await executionApi.shelf(channelId));
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "The shelf could not load");
    }
  }, [channelId]);

  useEffect(() => {
    void load();
  }, [load]);

  const simplify = async (id: string) => {
    setBusy(id);
    try {
      const res = await executionApi.simplify(id);
      toast("A simpler version was created. The original is untouched.", "success");
      window.location.assign(`/research/ideas/${res.id}`);
    } catch (e) {
      toast(e instanceof Error ? e.message : "Could not simplify that idea", "danger");
    } finally {
      setBusy(null);
    }
  };

  if (error && !shelf) return <Notice tone="warn">{error}</Notice>;
  if (!shelf) return <Skeleton className="h-64" />;

  return (
    <div className="flex flex-col gap-6">
      <p className="max-w-[62ch] text-sm leading-[1.55] text-muted">
        {shelf.total} ideas on this channel. {shelf.shortlist.length} can be filmed at a desk today,{" "}
        {shelf.simplifiable.length} could become filmable with one smaller action, and{" "}
        {shelf.future_projects.length} wait for more time or gear. Nothing here is deleted.
      </p>

      <Ledger label="Make today">
        {shelf.shortlist.length === 0 ? (
          <li className="py-2 text-sm text-muted">Nothing is filmable at a desk today yet.</li>
        ) : (
          shelf.shortlist.map((row) => (
            <LedgerRow
              key={row.id}
              href={`/record/${row.id}`}
              title={row.title}
              detail={[row.format.label, `total ~${row.total_minutes} min`, row.face_camera].join(" · ")}
              lead={<Status kind="live">Film today</Status>}
            />
          ))
        )}
      </Ledger>

      <Ledger label="Needs simplification">
        {shelf.simplifiable.length === 0 ? (
          <li className="py-2 text-sm text-muted">Nothing on the shelf needs simplifying right now.</li>
        ) : (
          shelf.simplifiable.map((row) => (
            <LedgerRow
              key={row.id}
              href={`/research/ideas/${row.id}`}
              title={row.title}
              detail={row.simplification.simpler_action}
              lead={<Status kind="planned">Future project</Status>}
              actions={
                <Button variant="ghost" size="sm" disabled={busy === row.id} onClick={() => void simplify(row.id)}>
                  {busy === row.id ? "Simplifying…" : "Simplify into a filmable version"}
                </Button>
              }
            />
          ))
        )}
      </Ledger>

      <Ledger label="Future projects">
        {shelf.future_projects.length === 0 ? (
          <li className="py-2 text-sm text-muted">No ideas are waiting on gear or time.</li>
        ) : (
          shelf.future_projects.map((row) => (
            <LedgerRow
              key={row.id}
              href={`/research/ideas/${row.id}`}
              title={row.title}
              detail={row.reason}
              lead={<Status kind="planned">Later</Status>}
            />
          ))
        )}
      </Ledger>

      <Card>
        <h3 className="text-sm font-semibold">Similar ideas</h3>
        {shelf.duplicate_groups.length === 0 ? (
          <p className="mt-1 text-sm text-muted">No near-duplicates on this channel.</p>
        ) : (
          <ul className="mt-2 flex flex-col gap-2">
            {shelf.duplicate_groups.map((group, i) => (
              <li key={i} className="text-sm">
                <span className="folio mr-2">{group.ids.length} similar</span>
                <span className="text-muted">{group.titles.filter(Boolean).join(" · ")}</span>
              </li>
            ))}
          </ul>
        )}
      </Card>

      <Ledger label="Already explored">
        {shelf.already_explored.length === 0 ? (
          <li className="py-2 text-sm text-muted">No idea has a finished script yet.</li>
        ) : (
          shelf.already_explored.map((row) => (
            <LedgerRow
              key={row.id}
              href={`/research/ideas/${row.id}`}
              title={row.title}
              detail={row.approved ? "Approved script" : "Script ready"}
              lead={<Status kind="done">Explored</Status>}
            />
          ))
        )}
      </Ledger>
    </div>
  );
}
