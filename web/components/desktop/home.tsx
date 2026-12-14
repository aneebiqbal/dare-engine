"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";
import { isTauri } from "@/lib/tauri";
import { Button, Card, Notice, PageState, Status } from "../ui";
import { WorkHeader } from "../work";
import { RecordingBar } from "./recording-bar";
import { DesktopOnboarding } from "./onboarding";

/**
 * The desktop home (Mission 019 §26–§29): recording and production are the
 * primary workflow, with research one tap away. Every action is a real route or
 * a real import; nothing is decorative.
 */

type Recent = { id: string; filename: string; duration_seconds: number; width: number; height: number };

export function DesktopHome() {
  const [recent, setRecent] = useState<Recent[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [importing, setImporting] = useState(false);
  const fileRef = useRef<HTMLInputElement | null>(null);
  const tauri = isTauri();

  const load = useCallback(async () => {
    try {
      const res = await api.studioRecordings();
      setRecent(res.items.slice(0, 4));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not read your recordings.");
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const onImport = async (file: File | undefined) => {
    if (!file) return;
    setImporting(true);
    setError(null);
    try {
      await api.studioUpload(file);
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Import failed.");
    } finally {
      setImporting(false);
    }
  };

  return (
    <div className="flex flex-col gap-8">
      <DesktopOnboarding />

      <WorkHeader
        eyebrow="Desktop"
        title={
          <>
            Record. Cut. <span className="cd-mark">Ship.</span>
          </>
        }
        status="idle"
        actions={
          <span className="font-mono text-xs text-muted">
            {tauri ? "this Mac" : "browser"}
          </span>
        }
      />

      <div id="record" className="scroll-mt-8">
        <RecordingBar />
      </div>

      {error ? <Notice tone="warn">{error}</Notice> : null}

      <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
        <Card className="flex flex-col gap-3">
          <h2 className="app-h3">Import a video</h2>
          <p className="text-sm leading-relaxed text-muted">
            Edit footage you already recorded. It stays on this Mac unless you publish it.
          </p>
          <div className="mt-auto">
            <Button variant="outline" size="sm" disabled={importing} onClick={() => fileRef.current?.click()}>
              {importing ? "Importing…" : "Choose a file"}
            </Button>
          </div>
        </Card>
        <Card className="flex flex-col gap-3">
          <h2 className="app-h3">Create something</h2>
          <p className="text-sm leading-relaxed text-muted">
            Start from an idea, a script or a challenge and let the Brain prepare it.
          </p>
          <div className="mt-auto">
            <Button variant="outline" size="sm" onClick={() => (window.location.href = "/create")}>
              Open the create flow
            </Button>
          </div>
        </Card>
        <Card className="flex flex-col gap-3">
          <h2 className="app-h3">Continue a video</h2>
          <p className="text-sm leading-relaxed text-muted">
            Your active scripts and productions, with the next step for each.
          </p>
          <div className="mt-auto">
            <Button variant="outline" size="sm" onClick={() => (window.location.href = "/studio")}>
              Open Studio
            </Button>
          </div>
        </Card>
      </div>

      <input
        ref={fileRef}
        type="file"
        accept="video/*,audio/*"
        className="hidden"
        onChange={(e) => void onImport(e.target.files?.[0])}
      />

      <section className="flex flex-col gap-3">
        <div className="flex items-center justify-between">
          <h2 className="app-h2">Recent on this Mac</h2>
          {recent && recent.length ? <Status kind="done">{recent.length} saved</Status> : null}
        </div>
        <PageState
          loading={recent === null}
          error={null}
          empty={recent !== null && recent.length === 0}
          emptyTitle="Nothing recorded yet"
          emptyBody="Your recordings appear here after you stop a take."
        >
          <ul className="flex flex-col gap-2">
            {recent?.map((r) => (
              <li
                key={r.id}
                className="flex flex-wrap items-center justify-between gap-3 rounded-[14px] border border-border bg-surface px-4 py-3"
              >
                <div className="min-w-0">
                  <p className="truncate text-sm font-medium">{r.filename}</p>
                  <p className="text-xs text-muted">
                    {r.duration_seconds ? `${r.duration_seconds.toFixed(1)}s · ` : ""}
                    {r.width ? `${r.width}×${r.height}` : ""}
                  </p>
                </div>
                <Button variant="ghost" size="sm" onClick={() => (window.location.href = "/admin/studio")}>
                  Open in Studio
                </Button>
              </li>
            ))}
          </ul>
        </PageState>
      </section>
    </div>
  );
}
