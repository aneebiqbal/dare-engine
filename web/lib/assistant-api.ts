// Global assistant dock client: chat + history. Browser-only, like
// lib/channel-api.ts — every call goes through the web app's /api proxy with
// the session cookie. api.ts is architect-owned, so the transport is local.
import { ApiError } from "./api";

function csrfToken(): string {
  if (typeof document === "undefined") return "";
  const match = document.cookie.match(/(?:^|;\s*)clipdesk_csrf=([^;]+)/);
  return match ? decodeURIComponent(match[1]) : "";
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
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
      const raw = data?.error?.message ?? data?.detail ?? data;
      detail = typeof raw === "string" ? raw : JSON.stringify(raw);
    } catch {
      /* keep statusText */
    }
    throw new ApiError(res.status, detail);
  }
  return (await res.json()) as T;
}

const get = <T>(path: string) => request<T>("GET", path);
const post = <T>(path: string, body: unknown = {}) => request<T>("POST", path, body);

/* ------------------------------------------------------------------ types */

export type AssistantContext = {
  pathname: string;
  topic_id?: string;
  idea_id?: string;
};

export type AssistantMessage = {
  id: string | null;
  role: string;
  text: string;
  created_at: string | null;
};

export type AssistantReply = {
  reply: string;
  message: AssistantMessage | null;
};

/* -------------------------------------------------------------- normalise */

function str(v: unknown): string | null {
  return typeof v === "string" && v.trim() ? v : null;
}

function message(raw: unknown): AssistantMessage | null {
  if (typeof raw !== "object" || raw === null) return null;
  const m = raw as Record<string, unknown>;
  const text = str(m.body) ?? str(m.text) ?? str(m.content) ?? str(m.message);
  if (!text) return null;
  return {
    id: str(m.id),
    role: str(m.role) ?? (m.user ? "user" : "assistant"),
    text,
    created_at: str(m.created_at) ?? str(m.at),
  };
}

export async function assistantHistory(): Promise<AssistantMessage[]> {
  const data = await get<unknown>("/assistant/history");
  const arr = Array.isArray(data)
    ? data
    : ((data as Record<string, unknown>)?.items ??
      (data as Record<string, unknown>)?.messages ??
      []);
  if (!Array.isArray(arr)) return [];
  return arr.map(message).filter((m): m is AssistantMessage => m !== null);
}

export async function assistantChat(
  text: string,
  context?: Record<string, unknown>,
): Promise<AssistantReply> {
  const data = await post<unknown>("/assistant/chat", { text, context: context ?? {} });
  const reply =
    str((data as Record<string, unknown>)?.reply) ??
    str((data as Record<string, unknown>)?.text) ??
    "";
  const msg = message((data as Record<string, unknown>)?.message) ?? message(data);
  return { reply, message: msg };
}
