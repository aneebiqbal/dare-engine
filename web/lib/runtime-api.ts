// Client for the local runtime status (A7: `api/app/runtime_status.py`) and the
// device pairing calls used by "Connect this computer".
import { ApiError } from "./api";

export type RuntimeModelState =
  | "NOT_INSTALLED" | "INSTALLED" | "AVAILABLE" | "LOADING" | "RUNNING"
  | "LOADED_IDLE" | "IDLE" | "OFFLINE" | "FAILED" | "UNKNOWN";

export type RuntimeDeviceRow = {
  id: string;
  name: string;
  status: "online" | "offline" | "pending" | "revoked";
  last_seen_at: string | null;
  capabilities: string[];
  memory: { used_gb: number | null; total_gb: number | null } | null;
  running_job: { id: string; kind: string | null; model: string | null } | null;
  tools: { ollama: boolean | null; mlx: boolean | null; ffmpeg: boolean | null };
  runtime_at?: string | null;
};

export type RuntimeModelRow = {
  name: string;
  purpose: string | null;
  runtime: "ollama" | "mlx" | "ffmpeg";
  device_id: string;
  device_name: string;
  state: RuntimeModelState;
  loaded: boolean | null;
  running_task: string | null;
  last_success_at: string | null;
  last_error: string | null;
  size_gb: number | null;
  detail?: string | null;
};

export type RuntimePayload = {
  generated_at: string;
  mode: string | null;
  heartbeat_seconds?: number;
  devices: RuntimeDeviceRow[];
  models: RuntimeModelRow[];
  setup: { connected: boolean; steps: string[]; pair_href: string };
};

/** A one-time connect ticket: the code is shown once and expires quickly. */
export type ConnectTicket = {
  device_id: string;
  pairing_code: string;
  expires_at: string;
  command: string;
};

/** One of the signed-in user's own computers. */
export type MyDevice = {
  id: string;
  name: string;
  status: "online" | "offline" | "pending";
  online: boolean;
  paired_at: string | null;
  last_seen_at: string | null;
  capabilities: string[];
  models: string[];
  models_available: number;
  busy: boolean;
  shared: boolean;
};

export type ModelTest = {
  job_id: string;
  status: "waiting_for_worker" | "running" | "done" | "failed" | string;
  model: string | null;
  output: string | null;
  error: string | null;
  stage: string | null;
};

function csrfToken(): string {
  if (typeof document === "undefined") return "";
  const match = document.cookie.match(/(?:^|;\s*)clipdesk_csrf=([^;]+)/);
  return match ? decodeURIComponent(match[1]) : "";
}

async function call<T>(method: string, path: string, body?: unknown): Promise<T> {
  const headers: Record<string, string> = {};
  if (body !== undefined) headers["Content-Type"] = "application/json";
  const csrf = csrfToken();
  if (csrf) headers["X-CSRF-Token"] = csrf;
  const res = await fetch(`/api${path}`, {
    method,
    headers,
    body: body !== undefined ? JSON.stringify(body) : undefined,
    cache: "no-store",
  });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const data = await res.json();
      const d = data?.error?.message ?? data?.detail;
      detail = typeof d === "string" ? d : JSON.stringify(data);
    } catch {
      /* keep statusText */
    }
    throw new ApiError(res.status, detail);
  }
  return (await res.json()) as T;
}

export const runtimeApi = {
  status: () => call<RuntimePayload>("GET", "/dashboard/runtime"),
  myDevices: () => call<{ items: MyDevice[] }>("GET", "/me/worker-devices"),
  connectDevice: (name?: string) =>
    call<ConnectTicket>("POST", "/me/worker-devices", name ? { name } : {}),
  revokeDevice: (id: string) =>
    call<{ revoked: boolean }>("POST", `/me/worker-devices/${encodeURIComponent(id)}/revoke`, {}),
  shareDevice: (id: string, shared: boolean) =>
    call<{ id: string; shared: boolean }>(
      "POST", `/me/worker-devices/${encodeURIComponent(id)}/share`, { shared }),
  testModel: (model: string) =>
    call<{ job_id: string }>("POST", "/dashboard/runtime/test", { model }),
  testResult: (jobId: string) =>
    call<ModelTest>("GET", `/dashboard/runtime/test/${encodeURIComponent(jobId)}`),
};
