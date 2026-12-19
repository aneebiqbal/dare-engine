"use client";

/**
 * Mission 024 — the creator feedback workspace.
 *
 * A report is a fact about the product, not a preference. It is stored with the
 * project, the stage and the exact build, and it never changes the learning
 * model on its own. The creator can attach a screenshot they authorise.
 */
import { useEffect, useMemo, useState } from "react";
import { usePathname } from "next/navigation";
import { Button, Dialog, Textarea, useToast } from "@/components/ui";

const CODES = [
  { id: "boring", label: "This idea is boring." },
  { id: "too_difficult", label: "This is too difficult." },
  { id: "dont_know", label: "I do not know what to record." },
  { id: "narration", label: "The narration feels unnatural." },
  { id: "demo", label: "The demonstration is not interesting." },
  { id: "edit", label: "The automatic edit is poor." },
  { id: "confusing", label: "This page is confusing." },
  { id: "broken", label: "Something is broken." },
  { id: "other", label: "Something else." },
];

const STAGES: [RegExp, string][] = [
  [/^\/$/, "today"],
  [/^\/brain/, "brain"],
  [/^\/channels/, "channels"],
  [/^\/ideas/, "ideas"],
  [/^\/research/, "research"],
  [/^\/scripts/, "scripts"],
  [/^\/record\//, "record"],
  [/^\/studio\/[^/]+\/edit/, "editor"],
  [/^\/studio\//, "studio"],
  [/^\/director/, "director"],
  [/^\/production/, "production"],
  [/^\/export/, "export"],
  [/^\/settings/, "settings"],
];

function stageFor(pathname: string) {
  return STAGES.find(([re]) => re.test(pathname))?.[1] ?? "other";
}

function ideaFor(pathname: string) {
  const match = pathname.match(/\/(?:research\/ideas|record|studio|director)\/([0-9a-f-]{36})/i);
  return match?.[1] ?? null;
}

export function FeedbackButton() {
  const pathname = usePathname() ?? "/";
  const toast = useToast();
  const [open, setOpen] = useState(false);
  const [code, setCode] = useState<string | null>(null);
  const [note, setNote] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  // A fixed button floats over a focused field on a phone, where the keyboard
  // shrinks the visual viewport but `position: fixed` does not move. Hide it
  // while a field is focused; it returns the moment the creator blurs.
  const [fieldFocused, setFieldFocused] = useState(false);

  useEffect(() => {
    const onIn = (e: FocusEvent) => {
      const t = e.target as HTMLElement | null;
      setFieldFocused(!!t && /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName));
    };
    const onOut = () => setFieldFocused(false);
    document.addEventListener("focusin", onIn);
    document.addEventListener("focusout", onOut);
    return () => {
      document.removeEventListener("focusin", onIn);
      document.removeEventListener("focusout", onOut);
    };
  }, []);

  const stage = useMemo(() => stageFor(pathname), [pathname]);
  const ideaId = useMemo(() => ideaFor(pathname), [pathname]);

  const submit = async () => {
    if (!code) return;
    setBusy(true);
    try {
      const form = new FormData();
      form.set("code", code);
      form.set("stage", stage);
      if (ideaId) form.set("idea_id", ideaId);
      if (note.trim()) form.set("note", note.trim());
      if (file) form.set("screenshot", file);
      const res = await fetch("/api/feedback", { method: "POST", body: form });
      if (!res.ok) throw new Error((await res.json().catch(() => null))?.detail ?? "could not send");
      toast("Thank you. It is recorded against this page and build.", "success");
      setOpen(false);
      setCode(null);
      setNote("");
      setFile(null);
    } catch (e) {
      toast(e instanceof Error ? e.message : "could not send", "danger");
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <button
        type="button"
        onClick={() => setOpen(true)}
        className={`fixed bottom-4 right-4 z-40 rounded-full border-[1.5px] border-text bg-surface px-3.5 py-2 text-[0.7rem] font-[560] uppercase tracking-[0.12em] text-text shadow-[0_6px_20px_rgba(0,0,0,.18)] transition-transform active:scale-[0.97] ${
          fieldFocused ? "hidden" : ""
        }`}
      >
        Feedback
      </button>
      <Dialog open={open} onClose={() => setOpen(false)} title="Report a problem">
        <p className="text-xs text-muted">
          Recorded against <span className="font-medium text-text">{stage}</span>
          {ideaId ? " and this project" : ""}. It does not change your preferences.
        </p>
        <div className="mt-3 flex flex-col gap-1.5">
          {CODES.map((c) => (
            <button
              key={c.id}
              type="button"
              onClick={() => setCode(c.id)}
              className={`rounded-lg px-3 py-2 text-left text-sm transition-colors ${
                code === c.id ? "bg-hi text-hi-ink" : "bg-surface-2 hover:bg-sand"
              }`}
            >
              {c.label}
            </button>
          ))}
        </div>
        <Textarea
          value={note}
          onChange={(e) => setNote(e.target.value)}
          placeholder="Anything else? What were you trying to do?"
          rows={3}
          className="mt-3"
        />
        <label className="mt-3 block text-[0.65rem] uppercase tracking-[0.14em] text-muted">
          Screenshot (optional)
          <input
            type="file"
            accept="image/*"
            onChange={(e) => setFile(e.target.files?.[0] ?? null)}
            className="mt-1 block w-full text-xs text-text file:mr-2 file:rounded-full file:border-0 file:bg-text file:px-3 file:py-1.5 file:text-[0.7rem] file:text-bg"
          />
        </label>
        <div className="mt-4 flex justify-end gap-2">
          <Button variant="ghost" size="sm" onClick={() => setOpen(false)}>Cancel</Button>
          <Button size="sm" onClick={() => void submit()} disabled={!code || busy}>
            {busy ? "Sending…" : "Send report"}
          </Button>
        </div>
      </Dialog>
    </>
  );
}