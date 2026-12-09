"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useState } from "react";
import {
  accountApi,
  accountError,
  type OrgDetail,
  type OrgInvite,
  type OrgRole,
  type OrgSummary,
} from "@/lib/account-api";
import { Badge, Button, Card, Field, Input, Notice, Select, Skeleton } from "./ui";

const ROLE_LABEL: Record<OrgRole, string> = { owner: "Owner", admin: "Admin", member: "Member" };

/** Compact list for the settings hub: which organizations, which is active. */
export function OrganizationSummary() {
  const [items, setItems] = useState<OrgSummary[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    accountApi.organizations().then((r) => setItems(r.items)).catch((e) => setError(accountError(e, "Could not load")));
  }, []);
  if (error) return <Notice tone="warn">{error}</Notice>;
  if (!items) return <Skeleton className="h-16" />;
  return (
    <Card>
      <div className="flex flex-col gap-3">
        <ul className="flex flex-col">
          {items.map((o) => (
            <li key={o.id} className="flex flex-wrap items-center justify-between gap-2 border-b border-border py-2 last:border-0">
              <span className="text-sm font-medium">
                {o.name}
                {o.active ? <Badge tone="success" className="ml-2">Active</Badge> : null}
              </span>
              <span className="text-xs text-muted">
                {ROLE_LABEL[o.role]} · {o.members} member{o.members === 1 ? "" : "s"}
                {o.plan ? ` · ${o.plan} plan` : ""}
              </span>
            </li>
          ))}
        </ul>
        <Link href="/settings/organization" className="inline-flex min-h-[2.75rem] items-center text-sm text-text underline decoration-border underline-offset-4 hover:text-accent">
          Manage organizations and members
        </Link>
      </div>
    </Card>
  );
}

function InviteAccept({ onJoined }: { onJoined: () => void }) {
  const params = useSearchParams();
  const token = params.get("invite");
  const [state, setState] = useState<"idle" | "busy" | "done">("idle");
  const [error, setError] = useState<string | null>(null);
  if (!token) return null;

  async function accept() {
    setState("busy");
    setError(null);
    try {
      await accountApi.acceptInvite(token as string);
      setState("done");
      onJoined();
    } catch (e) {
      setError(accountError(e, "Could not accept the invite"));
      setState("idle");
    }
  }

  return (
    <Card>
      <div className="flex flex-col gap-3">
        <h3 className="app-h3">You have been invited to an organization</h3>
        <p className="text-sm text-muted">
          Joining lets the organization&apos;s shared computers run your model jobs and lets its
          directors assign you work. Your channels and ideas stay yours.
        </p>
        {state === "done" ? (
          <Notice>You joined the organization.</Notice>
        ) : (
          <div>
            <Button onClick={accept} disabled={state === "busy"}>
              {state === "busy" ? "Joining…" : "Accept and join"}
            </Button>
          </div>
        )}
        {error ? <Notice tone="warn">{error}</Notice> : null}
      </div>
    </Card>
  );
}

function OrgPanel({ org, onChange }: { org: OrgSummary; onChange: () => void }) {
  const [detail, setDetail] = useState<OrgDetail | null>(null);
  const [invites, setInvites] = useState<OrgInvite[]>([]);
  const [email, setEmail] = useState("");
  const [role, setRole] = useState<OrgRole>("member");
  const [link, setLink] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const manager = org.role === "owner" || org.role === "admin";

  const load = useCallback(() => {
    accountApi.organization(org.id).then(setDetail).catch((e) => setError(accountError(e, "Could not load")));
    if (manager) accountApi.invites(org.id).then((r) => setInvites(r.items)).catch(() => setInvites([]));
  }, [org.id, manager]);

  useEffect(load, [load]);

  async function run(action: () => Promise<unknown>, after?: () => void) {
    setBusy(true);
    setError(null);
    try {
      await action();
      after?.();
      load();
    } catch (e) {
      setError(accountError(e, "That did not work"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card>
      <div className="flex flex-col gap-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h3 className="app-h3">
              {org.name}
              {org.active ? <Badge tone="success" className="ml-2">Active</Badge> : null}
              {org.personal ? <Badge tone="muted" className="ml-2">Personal</Badge> : null}
            </h3>
            <p className="text-xs text-muted">
              Your role: {ROLE_LABEL[org.role]}
              {org.plan ? ` · ${org.plan} plan (${org.plan_status ?? "active"})` : " · no plan assigned"}
            </p>
          </div>
          {!org.active ? (
            <Button variant="outline" size="sm" disabled={busy}
              onClick={() => run(() => accountApi.activateOrganization(org.id), onChange)}>
              Make active
            </Button>
          ) : null}
        </div>

        {detail === null && !error ? <Skeleton className="h-16" /> : null}
        {detail ? (
          <div className="flex flex-col gap-2">
            <span className="folio">Members</span>
            <ul className="flex flex-col">
              {detail.members.map((m) => (
                <li key={m.user_id} className="flex flex-wrap items-center justify-between gap-2 border-b border-border py-2 last:border-0">
                  <span className="min-w-0 text-sm">
                    <span className="font-medium">{m.display_name || m.email}</span>
                    {m.display_name && m.email ? <span className="ml-2 text-xs text-muted">{m.email}</span> : null}
                  </span>
                  <span className="flex items-center gap-2">
                    {manager && org.role === "owner" && !detail.personal ? (
                      <Select
                        aria-label={`Role for ${m.display_name || m.email}`}
                        value={m.role}
                        disabled={busy}
                        onChange={(e) => run(() => accountApi.setMemberRole(org.id, m.user_id, e.target.value as OrgRole))}
                      >
                        <option value="owner">Owner</option>
                        <option value="admin">Admin</option>
                        <option value="member">Member</option>
                      </Select>
                    ) : (
                      <Badge tone="muted">{ROLE_LABEL[m.role]}</Badge>
                    )}
                    {manager && !(detail.personal && m.role === "owner") ? (
                      <Button variant="ghost" size="sm" disabled={busy}
                        onClick={() => run(() => accountApi.removeMember(org.id, m.user_id), onChange)}>
                        Remove
                      </Button>
                    ) : null}
                  </span>
                </li>
              ))}
            </ul>
            {detail.shared_devices.length > 0 ? (
              <p className="text-xs text-muted">
                Shared computers: {detail.shared_devices.map((d) => d.name).join(", ")}. They run
                model jobs for members of this organization only.
              </p>
            ) : (
              <p className="text-xs text-muted">
                No computer is shared with this organization. An owner or admin can share one from{" "}
                <Link href="/settings/devices" className="underline">Your computers</Link>.
              </p>
            )}
          </div>
        ) : null}

        {manager ? (
          <div className="flex flex-col gap-3 border-t border-border pt-3">
            <span className="folio">Invite someone</span>
            <div className="grid gap-3 sm:grid-cols-[1fr_auto_auto] sm:items-end">
              <Field label="Email address">
                <Input type="email" value={email} onChange={(e) => setEmail(e.target.value)} />
              </Field>
              <Field label="Role">
                <Select value={role} onChange={(e) => setRole(e.target.value as OrgRole)}>
                  <option value="member">Member</option>
                  {org.role === "owner" ? <option value="admin">Admin</option> : null}
                  {org.role === "owner" ? <option value="owner">Owner</option> : null}
                </Select>
              </Field>
              <Button disabled={busy || !email}
                onClick={() => run(async () => {
                  const out = await accountApi.invite(org.id, email, role);
                  setLink(out.url);
                }, () => setEmail(""))}>
                Invite
              </Button>
            </div>
            {link ? (
              <Notice>
                Invite created. No email provider is set up yet, so send this link yourself; it
                works only for that address once it is verified:{" "}
                <span className="break-all font-mono text-xs">{link}</span>
              </Notice>
            ) : null}
            {invites.filter((i) => i.state === "open").length > 0 ? (
              <ul className="flex flex-col text-sm">
                {invites.filter((i) => i.state === "open").map((i) => (
                  <li key={i.id} className="flex items-center justify-between gap-2 py-1">
                    <span>{i.email} <span className="text-xs text-muted">({ROLE_LABEL[i.role]}, open)</span></span>
                    <Button variant="ghost" size="sm" disabled={busy}
                      onClick={() => run(() => accountApi.revokeInvite(org.id, i.id))}>
                      Revoke
                    </Button>
                  </li>
                ))}
              </ul>
            ) : null}
          </div>
        ) : null}
        {error ? <Notice tone="warn">{error}</Notice> : null}
      </div>
    </Card>
  );
}

function OrganizationSettingsInner() {
  const [items, setItems] = useState<OrgSummary[] | null>(null);
  const [name, setName] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(() => {
    accountApi.organizations().then((r) => setItems(r.items)).catch((e) => setError(accountError(e, "Could not load")));
  }, []);
  useEffect(load, [load]);

  async function create() {
    setBusy(true);
    setError(null);
    try {
      await accountApi.createOrganization(name.trim());
      setName("");
      load();
    } catch (e) {
      setError(accountError(e, "Could not create the organization"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex flex-col gap-4">
      <InviteAccept onJoined={load} />
      <p className="text-sm text-muted">
        An organization is who you work with. Your channels, ideas and scripts stay yours;
        what an organization shares is its computers (model jobs run only for its members)
        and production assignments between its directors, editors and creators. Your plan
        comes from your active organization.
      </p>
      {items === null && !error ? <Skeleton className="h-40" /> : null}
      {(items ?? []).map((o) => (
        <OrgPanel key={o.id} org={o} onChange={load} />
      ))}
      <Card>
        <div className="grid gap-3 sm:grid-cols-[1fr_auto] sm:items-end">
          <Field label="New team organization" hint="You will be its owner.">
            <Input value={name} maxLength={80} onChange={(e) => setName(e.target.value)} />
          </Field>
          <Button variant="outline" onClick={create} disabled={busy || !name.trim()}>
            Create
          </Button>
        </div>
      </Card>
      {error ? <Notice tone="warn">{error}</Notice> : null}
    </div>
  );
}

export function OrganizationSettings() {
  return (
    <Suspense fallback={<Skeleton className="h-40" />}>
      <OrganizationSettingsInner />
    </Suspense>
  );
}
