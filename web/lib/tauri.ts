"use client";

/**
 * The desktop bridge. Every function returns null/false in a browser, so the
 * same components degrade honestly instead of pretending native state exists.
 */

export type Invoke = (cmd: string, args?: Record<string, unknown>) => Promise<unknown>;

export function tauriInvoke(): Invoke | null {
  if (typeof window === "undefined") return null;
  const w = window as unknown as { __TAURI_INTERNALS__?: { invoke?: Invoke } };
  return w.__TAURI_INTERNALS__?.invoke ?? null;
}

export function isTauri(): boolean {
  return tauriInvoke() !== null;
}

export type CaptureSource = {
  id: number;
  x: number;
  y: number;
  width: number;
  height: number;
  pixels_wide: number;
  pixels_high: number;
  scale: number;
  main: boolean;
};

export type PermissionState = {
  screen_recording: boolean;
  accessibility: boolean;
  microphone: boolean | null;
  camera: boolean | null;
};

export type CaptureMark = { t: number; kind: string };

export type CaptureState = {
  recording: boolean;
  paused: boolean;
  seconds: number;
  marks: CaptureMark[];
};

export type CaptureResult = {
  path: string;
  webcam_path?: string;
  marks: CaptureMark[];
  seconds: number;
};

export type Region = { x: number; y: number; width: number; height: number };

export type CaptureDevice = { id: string; name: string };

export type CaptureDevices = { video: CaptureDevice[]; audio: CaptureDevice[] };
