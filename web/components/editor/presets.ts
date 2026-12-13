/** Editable visual presets. Each is a real ``set_style`` plan change. */
import type { StyleBlock } from "./types";

export type Preset = {
  id: string;
  label: string;
  hint: string;
  style: NonNullable<StyleBlock>;
};

const base = { padding: 0.08, cornerRadius: 14 };

export const PRESETS: Preset[] = [
  {
    id: "clean-demo",
    label: "Clean software demo",
    hint: "Graphite canvas, rounded frame, captions read clearly.",
    style: { ...base, aspect: "16:9", background: { kind: "solid", color: "#151515" } },
  },
  {
    id: "dark-tech",
    label: "Dark technology",
    hint: "Deep graphite gradient with a quiet lime edge.",
    style: {
      ...base,
      aspect: "16:9",
      background: {
        kind: "gradient",
        angle: 135,
        stops: [
          { color: "#151515", at: 0 },
          { color: "#242a12", at: 1 },
        ],
      },
    },
  },
  {
    id: "minimal-tutorial",
    label: "Minimal tutorial",
    hint: "Porcelain canvas that matches the app, no distraction.",
    style: { ...base, aspect: "16:9", cornerRadius: 12, background: { kind: "solid", color: "#F5F2EA" } },
  },
  {
    id: "vertical-short",
    label: "Vertical Short",
    hint: "9:16 with a taller rounded frame for Shorts and Reels.",
    style: {
      ...base,
      aspect: "9:16",
      cornerRadius: 18,
      background: {
        kind: "gradient",
        angle: 180,
        stops: [
          { color: "#151515", at: 0 },
          { color: "#2B2A27", at: 1 },
        ],
      },
    },
  },
  {
    id: "premium-walkthrough",
    label: "Premium product walkthrough",
    hint: "Paper canvas, generous padding, softer corners.",
    style: {
      aspect: "16:9",
      padding: 0.1,
      cornerRadius: 20,
      background: { kind: "solid", color: "#FBF9F4" },
    },
  },
  {
    id: "full-screen",
    label: "Simple full-screen recording",
    hint: "No canvas treatment: the recording fills the frame.",
    style: { aspect: "auto", padding: 0, cornerRadius: 0 },
  },
];
