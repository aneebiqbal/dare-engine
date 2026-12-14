/** The editor's view of the canonical ``drafts.plan`` (Mission 018).
 *
 * The plan is the single source of truth. These types mirror the JSON the API
 * stores; nothing here duplicates or replaces it.
 */

export type ZoomRegion = {
  id: string;
  start: number;
  end: number;
  focus_x: number;
  focus_y: number;
  zoom: number;
  reason?: string;
  confidence?: number;
  evidence?: Record<string, unknown>;
};

export type CameraBlock = {
  enabled?: boolean;
  transition?: number;
  easing?: string;
  regions: ZoomRegion[];
};

export type Background =
  | { kind: "solid"; color: string }
  | { kind: "gradient"; angle: number; stops: { color: string; at: number }[] }
  | { kind: "image"; key: string };

export type StyleBlock = {
  aspect?: string;
  padding?: number;
  cornerRadius?: number;
  background?: Background;
  backgroundBlur?: boolean;
} | null;

/** Versioned cursor contract (``cursor.version === 1``). */
export type CursorEffects = {
  version?: number;
  recording_id?: string | null;
  visible?: boolean;
  size?: number;
  smoothing?: number;
  click_emphasis?: boolean;
  click_ripple?: boolean;
  ripple_ms?: number;
  spotlight?: boolean;
  style?: "standard" | "minimal" | "high-contrast";
  baked_in?: boolean;
} | null;

/** Versioned webcam overlay contract (``webcam.version === 1``). */
export type WebcamBlock = {
  version?: number;
  recording_id?: string | null;
  source_start?: number;
  source_end?: number;
  timeline_start?: number;
  offset?: number;
  x?: number;
  y?: number;
  size?: number;
  shape?: "circle" | "rounded";
  crop?: number;
  mirror?: boolean;
  margin?: number;
  visible?: boolean;
} | null;

export type EditorItem = {
  index: number;
  scene: string;
  source_start: number;
  source_end: number;
  timeline_start: number;
  timeline_end: number;
  caption: string;
  narration?: string;
  speed: number;
  clamped?: boolean;
};

export type GraphicKind =
  | "title"
  | "label"
  | "callout"
  | "highlight"
  | "lower_third"
  | "progress"
  | "timer"
  | "counter"
  | "end_card";

/** One motion-graphics overlay (``plan.graphics.items``). */
export type Graphic = {
  id: string;
  kind: GraphicKind;
  start: number;
  end: number;
  x: number;
  y: number;
  animation?: string;
  fade_in?: number;
  fade_out?: number;
  visible?: boolean;
  text?: string;
  font_size?: number;
  color?: string;
  bold?: boolean;
  target_x?: number;
  target_y?: number;
  width?: number;
  height?: number;
  thickness?: number;
  title?: string;
  subtitle?: string;
  title_size?: number;
  subtitle_size?: number;
  accent?: string;
  track?: string;
  format?: string;
  since?: number;
  from?: number;
  to?: number;
  prefix?: string;
  suffix?: string;
};

export type EditorPlan = {
  idea_id?: string;
  title?: string | null;
  revision?: number;
  planned_duration_seconds: number;
  items: EditorItem[];
  camera: CameraBlock;
  style: StyleBlock;
  cursor?: CursorEffects;
  webcam?: WebcamBlock;
  graphics?: { version: number; items: Graphic[] } | null;
  treatment?: Record<string, unknown> | null;
  marks?: { t: number; label: string }[];
  captions?: boolean;
};

export type EditingCommand = Record<string, unknown> & { op: string };

export type Selection = { kind: "clip"; index: number } | { kind: "zoom"; id: string } | null;
