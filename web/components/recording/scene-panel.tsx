"use client";

/**
 * One scene of the recording workspace: what to say, show, record and
 * prepare, its assets and editing notes, and every action on it.
 * All content is the saved script version's; nothing here is generated.
 */
import Link from "next/link";
import { useRef, useState } from "react";
import { Badge, Button, Card } from "../ui";
import { fmtSeconds, recordingApi, type Scene, type Take, type Workspace } from "./recording-api";

const STATUS_TONE = { todo: "muted", recorded: "success", skipped: "needs" } as const;
const STATUS_LABEL = { todo: "To record", recorded: "Recorded", skipped: "Skipped" } as const;

function Block({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="min-w-0">
      <h4 className="folio mb-1">{label}</h4>
      <div className="text-sm leading-relaxed">{children}</div>
    </div>
  );
}

function List({ items, empty }: { items: string[]; empty: string }) {
  if (!items.length) return <p className="text-muted">{empty}</p>;
  return (
    <ul className="flex flex-col gap-1">
      {items.map((t) => (
        <li key={t} dir="auto" className="flex gap-2">
          <span aria-hidden className="text-accent">
            •
          </span>
          <span className="min-w-0">{t}</span>
        </li>
      ))}
    </ul>
  );
}

function TakeRow({
  take,
  index,
  busy,
  onUse,
}: {
  take: Take;
  index: number;
  busy: boolean;
  onUse: (take: Take) => void;
}) {
  const [playing, setPlaying] = useState(false);
  const isAudio = take.filename ? /\.(wav|m4a|mp3|aac)$/i.test(take.filename) : false;
  return (
    <li className="flex flex-col gap-2 py-2">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
        <span className="font-mono text-xs text-muted">Take {index}</span>
        <span className="min-w-0 truncate font-medium" title={take.filename ?? undefined}>
          {take.filename ?? "recording"}
        </span>
        {take.duration_seconds ? (
          <span className="font-mono text-xs text-muted">{fmtSeconds(take.duration_seconds)}</span>
        ) : null}
        {take.selected ? <Badge tone="success">Chosen</Badge> : null}
        {take.stale ? (
          <Badge tone="needs" className="normal-case tracking-normal">
            Recorded on v{take.script_version} — scene changed
          </Badge>
        ) : null}
        <span className="ml-auto flex gap-1.5">
          {take.file_ref ? (
            <Button size="sm" variant="ghost" onClick={() => setPlaying((p) => !p)} aria-expanded={playing}>
              {playing ? "Hide" : "Play"}
            </Button>
          ) : null}
          {!take.selected ? (
            <Button size="sm" variant="outline" disabled={busy} onClick={() => onUse(take)}>
              Use this take
            </Button>
          ) : null}
        </span>
      </div>
      {take.note ? (
        <p dir="auto" className="text-xs text-muted">
          {take.note}
        </p>
      ) : null}
      {playing && take.file_ref ? (
        isAudio ? (
          <audio controls src={recordingApi.takeUrl(take.file_ref)} className="w-full" />
        ) : (
          <video
            controls
            preload="metadata"
            src={recordingApi.takeUrl(take.file_ref)}
            className="aspect-video w-full max-w-xl rounded-md bg-black"
          />
        )
      ) : null}
    </li>
  );
}

export function ScenePanel({
  ws,
  scene,
  busy,
  onAct,
  onUpload,
  onSceneAction,
  onPrev,
  onNext,
}: {
  ws: Workspace;
  scene: Scene;
  busy: string | null;
  onAct: (action: "mark_recorded" | "mark_todo" | "skip" | "note" | "select_take", extra?: { note?: string; take_id?: string }) => void;
  onUpload: (file: File, note?: string) => void;
  onSceneAction: (kind: "rewrite" | "simplify") => void;
  onPrev: () => void;
  onNext: () => void;
}) {
  const fileInput = useRef<HTMLInputElement | null>(null);
  const [noteOpen, setNoteOpen] = useState(false);
  const [note, setNote] = useState(scene.progress.note ?? "");
  const [takeNote, setTakeNote] = useState("");
  const p = scene.progress;
  const first = scene.n === ws.scenes[0]?.n;
  const last = scene.n === ws.scenes[ws.scenes.length - 1]?.n;
  const takes = p.takes;
  const lines = scene.brief.say;

  return (
    <Card className="flex flex-col gap-5">
      <header className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="font-mono text-xs uppercase tracking-[0.14em] text-accent">
            Scene {scene.n} of {ws.scenes.length}
          </p>
          <h2 dir="auto" className="mt-1 text-xl font-semibold">
            {scene.purpose}
          </h2>
          <p className="mt-1 font-mono text-xs text-muted">
            {fmtSeconds(scene.start_s)}–{fmtSeconds(scene.start_s + scene.duration_s)} ·{" "}
            {scene.duration_s}s{scene.duration_estimated ? " (estimated from the words)" : ""} · {scene.words} words
          </p>
        </div>
        <div className="flex flex-col items-end gap-1">
          <Badge tone={STATUS_TONE[p.status]}>{STATUS_LABEL[p.status]}</Badge>
          {p.stale ? (
            <span className="max-w-[16rem] text-right text-xs text-danger">
              Marked {p.stored_status} on v{p.set_on_version}; the scene changed since, so record it again.
            </span>
          ) : null}
        </div>
      </header>

      <section aria-label="What to say" className="rounded-md bg-surface-2 p-4">
        <h3 className="folio mb-2">Say</h3>
        {lines.length || scene.depends_on_real_result ? (
          <ol className="flex flex-col gap-2">
            {lines.map((line, i) => (
              <li key={`${i}-${line}`} dir="auto" className="border-s-2 border-accent ps-3 text-lg leading-snug">
                {line}
              </li>
            ))}
            {scene.depends_on_real_result ? (
              <li dir="auto" className="border-s-2 border-[var(--warn,#b0781e)] ps-3 text-lg leading-snug text-[var(--warn,#b0781e)]">
                {scene.result_placeholder || "[Record the real result here — do not script it]"}
              </li>
            ) : null}
          </ol>
        ) : (
          <p className="text-sm text-muted">No spoken lines in this scene.</p>
        )}
      </section>

      <div className="grid gap-5 md:grid-cols-2">
        <Block label="Show">
          <p dir="auto">{scene.brief.show || <span className="text-muted">No visual direction saved.</span>}</p>
        </Block>
        <Block label="Record">
          <List items={scene.brief.record} empty="No camera or action note saved." />
        </Block>
        <Block label="Prepare">
          <List items={scene.brief.prepare} empty="Nothing scene-specific. See “Before you start”." />
        </Block>
        <Block label="Required assets">
          <List items={scene.brief.assets} empty="No B-roll or extra shots for this scene." />
        </Block>
        <Block label="Editing notes">
          <List items={scene.brief.editing} empty="No editing notes saved." />
        </Block>
        <Block label="Your note">
          {noteOpen ? (
            <div className="flex flex-col gap-2">
              <label className="sr-only" htmlFor={`note-${scene.n}`}>
                Note for scene {scene.n}
              </label>
              <textarea
                id={`note-${scene.n}`}
                dir="auto"
                rows={3}
                maxLength={2000}
                value={note}
                onChange={(e) => setNote(e.target.value)}
                className="w-full rounded-md bg-surface-2 p-2 text-sm ring-1 ring-border focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
              />
              <div className="flex gap-2">
                <Button
                  size="sm"
                  disabled={busy !== null}
                  onClick={() => {
                    onAct("note", { note });
                    setNoteOpen(false);
                  }}
                >
                  Save note
                </Button>
                <Button size="sm" variant="ghost" onClick={() => setNoteOpen(false)}>
                  Cancel
                </Button>
              </div>
            </div>
          ) : (
            <div className="flex flex-col items-start gap-1">
              {p.note ? (
                <p dir="auto" className="whitespace-pre-line">
                  {p.note}
                </p>
              ) : (
                <p className="text-muted">No note yet.</p>
              )}
              <Button size="sm" variant="ghost" className="-ms-4" onClick={() => setNoteOpen(true)}>
                {p.note ? "Edit note" : "Add note"}
              </Button>
            </div>
          )}
        </Block>
      </div>

      <section aria-label="Takes" className="flex flex-col gap-2 border-t border-border pt-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-sm font-semibold">
            Takes <span className="font-mono text-xs font-normal text-muted">{takes.length}</span>
          </h3>
          <div className="flex flex-wrap items-center gap-2">
            <label className="sr-only" htmlFor={`take-note-${scene.n}`}>
              Note for the next take
            </label>
            <input
              id={`take-note-${scene.n}`}
              dir="auto"
              placeholder="Take note (optional)"
              value={takeNote}
              maxLength={200}
              onChange={(e) => setTakeNote(e.target.value)}
              className="w-44 rounded-md bg-surface-2 px-2 py-1.5 text-sm ring-1 ring-border focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
            />
            <input
              ref={fileInput}
              type="file"
              accept="video/*,audio/*,.mp4,.mov,.m4v,.mkv,.webm,.wav,.m4a,.mp3,.aac"
              className="sr-only"
              aria-label={`Attach a recording to scene ${scene.n}`}
              data-testid="take-file"
              onChange={(e) => {
                const f = e.target.files?.[0];
                if (f) onUpload(f, takeNote || undefined);
                e.target.value = "";
                setTakeNote("");
              }}
            />
            <Button size="sm" variant="outline" disabled={busy !== null} onClick={() => fileInput.current?.click()}>
              {busy === "upload" ? "Uploading…" : takes.length ? "Record another take" : "Attach recording"}
            </Button>
          </div>
        </div>
        {takes.length ? (
          <ul className="divide-y divide-border">
            {takes.map((t, i) => (
              <TakeRow
                key={t.id}
                take={t}
                index={i + 1}
                busy={busy !== null}
                onUse={(take) => onAct("select_take", { take_id: take.id })}
              />
            ))}
          </ul>
        ) : (
          <p className="text-sm text-muted">
            No take attached yet. Record the scene, then attach the file (video or audio). It is stored with your
            recordings and only you can open it.
          </p>
        )}
      </section>

      <footer className="flex flex-wrap items-center gap-2 border-t border-border pt-4">
        <Button size="sm" variant="ghost" disabled={first} onClick={onPrev} aria-label="Previous scene">
          ← Previous
        </Button>
        <Link
          href={`/production/teleprompter/${ws.idea_id}?scene=${scene.n}`}
          className="rounded-md px-4 py-2 text-sm ring-surface hover:bg-surface-2"
        >
          Teleprompter
        </Link>
        {p.status === "recorded" ? (
          <Button size="sm" variant="outline" disabled={busy !== null} onClick={() => onAct("mark_todo")}>
            Undo recorded
          </Button>
        ) : (
          <Button size="sm" disabled={busy !== null} onClick={() => onAct("mark_recorded")}>
            Mark recorded
          </Button>
        )}
        {p.status === "skipped" ? (
          <Button size="sm" variant="ghost" disabled={busy !== null} onClick={() => onAct("mark_todo")}>
            Unskip
          </Button>
        ) : (
          <Button size="sm" variant="ghost" disabled={busy !== null} onClick={() => onAct("skip")}>
            Skip scene
          </Button>
        )}
        <span className="mx-1 hidden h-5 w-px bg-border sm:inline-block" aria-hidden />
        <Button
          size="sm"
          variant="ghost"
          disabled={busy !== null}
          onClick={() => onSceneAction("rewrite")}
          title={ws.capabilities.rewrite ? "Write a new version of this scene" : "Not available on this server yet"}
        >
          Rewrite scene
        </Button>
        <Button
          size="sm"
          variant="ghost"
          disabled={busy !== null}
          onClick={() => onSceneAction("simplify")}
          title={ws.capabilities.simplify ? "Make the instructions easier to record" : "Not available on this server yet"}
        >
          Simplify instructions
        </Button>
        <Button size="sm" variant="ghost" className="ms-auto" disabled={last} onClick={onNext} aria-label="Next scene">
          Next →
        </Button>
      </footer>
    </Card>
  );
}
