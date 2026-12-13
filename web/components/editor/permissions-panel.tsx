"use client";

import { useState } from "react";
import { Button, Status } from "@/components/ui";

type Perm = {
  id: string;
  label: string;
  detail: string;
  optional: boolean;
};

const PERMS: Perm[] = [
  {
    id: "screen",
    label: "Screen recording",
    detail: "Needed by the trusted Clipdesk helper to capture the display.",
    optional: false,
  },
  {
    id: "microphone",
    label: "Microphone",
    detail: "Records your narration and the demonstration's sound.",
    optional: false,
  },
  {
    id: "camera",
    label: "Camera",
    detail: "Optional face-camera overlay for talking-head shots.",
    optional: true,
  },
  {
    id: "accessibility",
    label: "Accessibility",
    detail: "Required only for the native cursor-telemetry collector.",
    optional: true,
  },
];

/**
 * Honest permission onboarding. The browser can only report what it has been
 * granted; the macOS helper permissions are shown as an explicit state, never
 * guessed. Denying one never disables the rest of the editor.
 */
export function PermissionsPanel() {
  const [state, setState] = useState<Record<string, "unknown" | "granted" | "denied">>({});
  const [busy, setBusy] = useState<string | null>(null);

  const request = async (id: string) => {
    setBusy(id);
    try {
      if (id === "screen") {
        const media = await navigator.mediaDevices.getDisplayMedia({ video: true });
        media.getTracks().forEach((t) => t.stop());
        setState((s) => ({ ...s, screen: "granted" }));
      } else {
        const media = await navigator.mediaDevices.getUserMedia({
          video: id === "camera",
          audio: id === "microphone",
        });
        media.getTracks().forEach((t) => t.stop());
        setState((s) => ({ ...s, [id]: "granted" }));
      }
    } catch {
      setState((s) => ({ ...s, [id]: "denied" }));
    } finally {
      setBusy(null);
    }
  };

  return (
    <div className="flex flex-col gap-3 p-4">
      <div>
        <h3 className="app-h3">Permissions</h3>
        <p className="mt-1 text-xs leading-relaxed text-muted">
          These gate capture, not editing. Everything else works without them.
        </p>
      </div>
      {PERMS.map((perm) => {
        const value = state[perm.id] ?? "unknown";
        return (
          <div key={perm.id} className="rounded-[10px] border border-border p-3">
            <div className="flex items-center justify-between gap-2">
              <span className="text-sm font-medium">{perm.label}</span>
              {value === "granted" ? (
                <Status kind="done">Granted</Status>
              ) : value === "denied" ? (
                <Status kind="failed">Denied</Status>
              ) : (
                <Status kind="planned">Not requested</Status>
              )}
            </div>
            <p className="mt-1 text-xs text-muted">{perm.detail}</p>
            <div className="mt-2 flex items-center gap-2">
              {perm.id === "accessibility" ? (
                <span className="font-mono text-[0.66rem] uppercase tracking-[0.1em] text-muted">
                  Granted in System Settings → Privacy & Security
                </span>
              ) : (
                <Button variant="outline" size="sm" disabled={busy !== null} onClick={() => void request(perm.id)}>
                  {busy === perm.id ? "Requesting…" : value === "denied" ? "Retry" : "Request"}
                </Button>
              )}
            </div>
          </div>
        );
      })}
    </div>
  );
}
