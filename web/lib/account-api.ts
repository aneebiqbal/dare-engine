/** Account, organization, plan and session endpoints (browser only, via the
 * same-origin /api proxy). Kept apart from lib/api.ts so these screens do not
 * depend on the shared client's cache rules. */

export class AccountApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
    this.name = "AccountApiError";
  }
}

function csrfToken(): string {
  if (typeof document === "undefined") return "";
  const match = document.cookie.match(/(?:^|;\s*)clipdesk_csrf=([^;]+)/);
  return match ? decodeURIComponent(match[1]) : "";
}

async function call<T>(method: string, path: string, body?: unknown): Promise<T> {
  const headers: Record<string, string> = {};
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (method !== "GET") {
    let csrf = csrfToken();
    if (!csrf) {
      await fetch("/api/auth/csrf", { cache: "no-store" }).catch(() => undefined);
      csrf = csrfToken();
    }
    if (csrf) headers["X-CSRF-Token"] = csrf;
  }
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
    throw new AccountApiError(res.status, detail);
  }
  return (await res.json()) as T;
}

export function accountError(e: unknown, fallback: string): string {
  return e instanceof Error && e.message ? e.message : fallback;
}

export type Verification = {
  email: string | null;
  verified: boolean;
  verified_at: string | null;
  via: string | null;
};

export type SessionItem = {
  id: string | null;
  created_at: string | null;
  last_seen_at: string | null;
  expires_at: string | null;
  user_agent: string | null;
  network: string | null;
  current: boolean;
};

export type OrgRole = "owner" | "admin" | "member";

export type OrgSummary = {
  id: string;
  name: string;
  role: OrgRole;
  personal: boolean;
  active: boolean;
  members: number;
  plan: string | null;
  plan_status: string | null;
};

export type OrgDetail = {
  id: string;
  name: string;
  personal: boolean;
  plan: string | null;
  plan_status: string | null;
  my_role: OrgRole;
  members: { user_id: string; email: string | null; display_name: string | null; role: OrgRole }[];
  shared_devices: { id: string; name: string; owner_id: string; last_seen_at: string | null }[];
};

export type OrgInvite = {
  id: string;
  email: string;
  role: OrgRole;
  created_at: string;
  expires_at: string;
  state: "open" | "accepted" | "revoked" | "expired";
};

export type LimitRow = {
  label: string;
  limit: number | null;
  used: number | null;
  period: string | null;
};

export type Entitlements = {
  organization_id: string | null;
  plan: string | null;
  status: string | null;
  source: "plan" | "default_plan" | "settings";
  exempt: boolean;
  email_verified: boolean;
  verification_required: boolean;
  limits: Record<string, LimitRow>;
};

export const accountApi = {
  // verification and password
  verification: () => call<Verification>("GET", "/auth/verification"),
  requestVerification: () =>
    call<{ ok: boolean; verified: boolean }>("POST", "/auth/verify-email/request", {}),
  confirmVerification: (token: string) =>
    call<{ ok: boolean; verified: boolean }>("POST", "/auth/verify-email/confirm", { token }),
  forgotPassword: (email: string) =>
    call<{ ok: boolean; message: string }>("POST", "/auth/forgot-password", { email }),

  // sessions
  sessions: () => call<{ items: SessionItem[] }>("GET", "/auth/sessions"),
  revokeSession: (id: string) =>
    call<{ revoked: boolean; current: boolean }>(
      "POST", `/auth/sessions/${encodeURIComponent(id)}/revoke`, {}),
  revokeOtherSessions: () => call<{ revoked: number }>("POST", "/auth/sessions/revoke-others", {}),

  // privacy
  deleteAccount: (password: string | null, confirm?: string) =>
    call<{ ok: boolean }>("POST", "/account/delete", password ? { password } : { confirm }),

  // organizations
  organizations: () =>
    call<{ items: OrgSummary[]; platform_admin: boolean }>("GET", "/me/organizations"),
  createOrganization: (name: string) =>
    call<{ id: string; name: string }>("POST", "/me/organizations", { name }),
  activateOrganization: (id: string) =>
    call<{ id: string }>("POST", `/me/organizations/${encodeURIComponent(id)}/activate`, {}),
  organization: (id: string) => call<OrgDetail>("GET", `/organizations/${encodeURIComponent(id)}`),
  renameOrganization: (id: string, name: string) =>
    call<{ id: string; name: string }>("PATCH", `/organizations/${encodeURIComponent(id)}`, { name }),
  invites: (id: string) =>
    call<{ items: OrgInvite[] }>("GET", `/organizations/${encodeURIComponent(id)}/invites`),
  invite: (id: string, email: string, role: OrgRole) =>
    call<{ id: string; url: string; expires_at: string }>(
      "POST", `/organizations/${encodeURIComponent(id)}/invites`, { email, role }),
  revokeInvite: (id: string, inviteId: string) =>
    call<{ revoked: boolean }>(
      "POST",
      `/organizations/${encodeURIComponent(id)}/invites/${encodeURIComponent(inviteId)}/revoke`,
      {},
    ),
  acceptInvite: (token: string) =>
    call<{ organization_id: string; role: OrgRole }>(
      "POST", "/organizations/invites/accept", { token }),
  setMemberRole: (id: string, userId: string, role: OrgRole) =>
    call<{ role: OrgRole }>(
      "PATCH",
      `/organizations/${encodeURIComponent(id)}/members/${encodeURIComponent(userId)}`,
      { role },
    ),
  removeMember: (id: string, userId: string) =>
    call<{ removed: boolean }>(
      "DELETE", `/organizations/${encodeURIComponent(id)}/members/${encodeURIComponent(userId)}`),

  // plan
  entitlements: () => call<Entitlements>("GET", "/me/entitlements"),
};
