"use client";

import { useCallback, useEffect, useState } from "react";
import {
  tauriInvoke,
  type CaptureDevice,
  type CaptureDevices,
  type PermissionState,
} from "@/lib/tauri";
import { Button, Dialog, Status } from "../ui";

/**
 * First-run desktop onboarding (Mission 019 §6–§7).
 *
 * It answers four questions honestly — what Clipdesk does, where recordings
 * live, which permissions are actually granted, and what to do first — and it
 * never blocks editing. Imported-media editing works without Screen Recording.
 */

const STORAGE_KEY = "clipdesk.onboarding.v1";

type Action = "record" | "create" | "import" | "channel";

export function DesktopOnboarding() {
  const invoke = tauriInvoke();
  const [open, setOpen] = useState(false);
  const [dir, setDir] = useState<string | null>(null);
  const [perms, setPerms] = useState<PermissionState | null>(null);
  const [devices, setDevices] = useState<CaptureDevices>({ video: [], audio: [] });
  const [busy, setBusy] = useState<string | null>(null);
  const [fileRef, setFileRef] = useState<HTMLInputElement | null>(null);

  useEffect(() => {
    try {
      if (localStorage.getItem(STORAGE_KEY) !== "1") setOpen(true);
    } catch {
      setOpen(true);
    }
  }, []);

  const load = useCallback(async () => {
    if (!invoke) return;
    try {
      const [d, p, dev] = await Promise.all([
        invoke("recordings_dir") as Promise<string | null>,
        invoke("capture_permissions") as Promise<PermissionState | null>,
        invoke("capture_devices") as Promise<CaptureDevices | null>,
      ]);
      if (typeof d === "string") setDir(d);
      if (p) setPerms(p);
      if (dev) setDevices(dev);
    } catch {
      /* onboarding still works without the helper */
    }
  }, [invoke]);

  useEffect(() => {
    if (open) void load();
  }, [open, load]);

  const close = () => {
    try {
      localStorage.setItem(STORAGE_KEY, "1");
    } catch {
      /* ignore */
    }
    setOpen(false);
  };

  const request = async (id: Action | "screen" | "microphone" | "camera" | "accessibility") => {
    setBusy(id);
    try {
      if (id === "screen") {
        await invoke?.("request_screen_recording");
      } else if (id === "microphone" || id === "camera") {
        const media = await navigator.mediaDevices.getUserMedia(
          id === "camera" ? { video: true } : { audio: true },
        );
        media.getTracks().forEach((t) => t.stop());
      } else if (id === "record" || id === "create" || id === "import" || id === "channel") {
        close();
        if (id === "record") {
          document.getElementById("record")?.scrollIntoView({ behavior: "smooth", block: "start" });
        } else if (id === "create") {
          window.location.href = "/create";
        } else if (id === "channel") {
          window.location.href = "/channels";
        } else if (fileRef) {
          fileRef.click();
        }
        return;
      }
      await load();
    } catch {
      /* the creator can retry */
    } finally {
      setBusy(null);
    }
  };

  const perm = (on: boolean | null, optional = false) => (
    <Status kind={on === null ? "muted" : on ? "done" : optional ? "preview" : "failed"}>
      {on === null ? "Check" : on ? "Granted" : optional ? "Not granted" : "Needed"}
    </Status>
  );

  return (
    <>
      <input
        ref={setFileRef}
        type="file"
        accept="video/*,audio/*"
        className="hidden"
        onChange={(e) => e.target.files?.[0] && (window.location.href = "/admin/studio")}
      />
      <Dialog open={open} onClose={close} title="Welcome to Clipdesk">
        <div className="flex flex-col gap-5">
          <p className="max-w-[58ch] text-[0.9375rem] leading-[1.55] text-muted">
            Clipdesk turns something you recorded into a finished video: it styles
            the screen, follows the interesting parts with the camera, and helps you
            cut, narrate and export it. Everything stays on this Mac.
          </p>

          <dl className="flex flex-col gap-3 border-y border-border py-4">
            <div className="flex items-start justify-between gap-4">
              <dt className="folio">Recordings</dt>
              <dd className="text-right font-mono text-[0.72rem] leading-[1.5] text-muted">
                {dir ?? "Inside the Clipdesk app container"}
              </dd>
            </div>
            <div className="flex items-start justify-between gap-4">
              <dt className="folio">Screen recording</dt>
              <dd>{perm(perms?.screen_recording ?? null)}</dd>
            </div>
            <div className="flex items-start justify-between gap-4">
              <dt className="folio">Microphone</dt>
              <dd>{perm(perms?.microphone ?? (devices.audio.length ? null : null), true)}</dd>
            </div>
            <div className="flex items-start justify-between gap-4">
              <dt className="folio">Camera</dt>
              <dd>{perm(perms?.camera ?? (devices.video.some((d) => /camera|face ?time/i.test(d.name)) ? null : null), true)}</dd>
            </div>
            <div className="flex items-start justify-between gap-4">
              <dt className="folio">Accessibility</dt>
              <dd>{perm(perms?.accessibility ?? null, true)}</dd>
            </div>
          </dl>

          <p className="text-xs leading-relaxed text-muted">
            Screen Recording and Accessibility are requested by macOS when you first
            record. Editing an imported video needs neither.
          </p>

          <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
            <Button variant="primary" size="lg" disabled={busy !== null} onClick={() => void request("record")}>
              Record my screen
            </Button>
            <Button variant="outline" size="lg" disabled={busy !== null} onClick={() => void request("create")}>
              Make a creative video
            </Button>
            <Button variant="outline" size="lg" disabled={busy !== null} onClick={() => void request("import")}>
              Import an existing video
            </Button>
            <Button variant="ghost" size="lg" disabled={busy !== null} onClick={() => void request("channel")}>
              Connect my channel
            </Button>
          </div>

          <div className="flex flex-wrap gap-2">
            <Button variant="ghost" size="sm" onClick={() => void request("screen")}>
              {busy === "screen" ? "Requesting…" : "Grant Screen Recording"}
            </Button>
            <Button variant="ghost" size="sm" onClick={() => void request("microphone")}>
              Grant microphone
            </Button>
            <Button variant="ghost" size="sm" onClick={() => void request("camera")}>
              Grant camera
            </Button>
            <Button variant="ghost" size="sm" onClick={close}>
              Skip for now
            </Button>
          </div>
        </div>
      </Dialog>
    </>
  );
}
