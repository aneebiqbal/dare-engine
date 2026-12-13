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
  marks?: { t: number; label: string }[];
  captions?: boolean;
};

export type EditingCommand = Record<string, unknown> & { op: string };

export type Selection = { kind: "clip"; index: number } | { kind: "zoom"; id: string } | null;
