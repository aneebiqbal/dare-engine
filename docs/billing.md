# Tenancy, plans and billing

**Draft for human review.** Billing is scaffolding only: test mode, no payment
provider, no live keys, nothing activated. Nothing on this page charges anyone.

This page covers four things that ship together:

1. organizations (the tenant boundary)
2. plan entitlements
3. billing scaffolding (subscription states and a signed webhook)
4. account security: email verification, password reset, sessions, backups

Code: `api/app/orgs.py`, `api/app/user_limits.py`, `api/app/billing.py`,
`api/app/email_outbox.py`, `api/app/auth.py`, `api/app/account.py`.
Migrations: `0072_organizations.sql`, `0073_plans_billing.sql`,
`0074_auth_tokens_sessions.sql`. All three are additive and idempotent.

## 1. Organizations

| Table | Purpose |
|---|---|
| `organizations` | One row per tenant. `personal_owner_id` is set for a user's personal organization (exactly one per user; deleted with the user). Team organizations have it NULL. |
| `organization_members` | `(organization_id, user_id, role)`. The role is `owner`, `admin` or `member`. |
| `organization_invites` | A consent-based invite: email, role, SHA-256 of the token, expiry of 7 days, accepted or revoked. |
| `users.active_organization_id` | The organization the user is working in. Plan limits and the device-sharing default come from it. |
| `worker_devices.organization_id` | The one organization a shared device serves. |

**Backfill.** Migration 0072 gives every existing user a personal
organization and makes them its owner and its active organization.

- A device that was already `shared` is now shared with its owner's personal
  organization only.
- **Deployment note:** before 0072, a shared device ran every account's jobs. After it, the device runs only the jobs of members of its organization. If an owner relied on one shared Mac for other accounts, they must:
  1. create a team organization,
  2. invite those people, who accept after verifying their email,
  3. share the device with that organization (Settings → Your computers).

  Until then, other accounts' jobs wait for their own computer.

### What an organization shares

Only these are shared, and never across organizations:

- **Shared computers.** `worker_protocol.claim_jobs` claims a job only when:
  - its `user_id` is the device owner, or
  - the device is shared and the job owner is a member of `worker_devices.organization_id`, and the device owner is still a member of it, or
  - the device owner is the platform admin and the job has no owner (`user_id IS NULL`, system work).

  Removing a member from an organization unshares every device of theirs that was shared with it.
- **Production assignment and the director/editor views:**
  - `/director/team` lists only people who share an organization with the caller.
  - `/director/today` filters every query (channels, ideas, runs, recordings, clips) to those people.
  - `POST /ideas/{id}/assign` requires the director, the idea's owner and the assignee to share an organization. Otherwise it returns 404.

Channels, ideas, research runs and scripts stay owned by one user, as before.

### Roles

| Who | Can |
|---|---|
| org `owner` | Everything below. Grant or revoke `owner`/`admin`. Cannot demote or remove the last owner. |
| org `admin` | Invite members, remove members, rename the organization, share a device with it. |
| org `member` | See the organization and its members. Leave it. |
| platform admin (`users.role = 'admin'`) | **Global by design.** Operates the deployment: users, keys, jobs, plans, billing test transitions and every organization. It is not an organization role. Treat it as operator access and grant it only to operators. |

An org role grants nothing outside its organization. A non-member gets 404 for
an organization's routes, so a non-member cannot even confirm the organization
exists. A plain member gets 403 for admin actions.

Accepting an invite requires all three of these:

- you are signed in
- the account's email is the invited address
- that address is verified

Without these, an attacker who signs up with someone else's address could join
that person's team and receive its work.

### Integration keys are deployment-level

Provider keys are managed in `keys.py` and are **platform-admin only and
shared by every tenant**. A tenant cannot add its own keys yet. Paid usage is
capped per day:

- for the whole deployment (`web_research.reserve_daily`)
- per user (`provider_user_usage`, migration 0075)
- per organization by plan (`paid_credits_daily`, below)

Per-tenant keys would need:

- a `organization_id` column on `integration_keys`
- key resolution by the job owner's organization
- a separate encryption key, not `SESSION_SECRET`

## 2. Plans and entitlements

`plans` holds `free`, `pro` and `team`. `organization_plans` holds which plan an
organization is on and its subscription state. Limits are JSON:

- A missing key falls back.
- `null` means unlimited.
- A number is the cap.

| Limit | Counted | free | pro | team |
|---|---|---|---|---|
| `research_requests_daily` | per user, per UTC day (audit log) | 10 | 40 | 200 |
| `script_writes_daily` | per user, per day | 10 | 30 | 150 |
| `studio_actions_daily` | per user, per day | 20 | 60 | 300 |
| `channel_audits_daily` | per user, per day | 3 | 12 | 50 |
| `channels` | per user (a new channel; re-attaching is allowed) | 1 | 5 | 25 |
| `devices` | per user, paired computers (checked at code issue and at redemption) | 1 | 2 | 10 |
| `members` | per organization, members plus open invites | 1 | 1 | 10 |
| `paid_credits_daily` | per organization, per day (`organization_usage`) | 5 | 30 | 150 |

`user_limits` takes the plan from the user's **active** organization and picks
the limits from the first rule that matches:

| # | When | Limits used |
|---|---|---|
| 1 | Status is `trialing`, `active` or `past_due` (`past_due` is the payment grace period) | Plan limits, merged with `limits_override` |
| 2 | Status is `canceled` | The `free` plan |
| 3 | No row, and `DEFAULT_PLAN` is set | The plan it names. A commercial deployment sets `DEFAULT_PLAN=free`. |
| 4 | Otherwise | The deployment settings (`USER_DAILY_*`), with no cap on the newer limits. |

Rule 4 is the state of every account when 0073 is applied, so applying it
changes no one's limits.

Enforcement:

- **Server-side:** `user_limits.enforce` is called by existing research, script, Studio and audit routes. `enforce_channels` is called from `creators.add_channel`. `enforce_devices` is called from pairing, and `enforce_members` from invites.
- **Refusals:** a daily limit returns 429 and a count limit returns 403.
- **Exemption:** the platform admin is exempt.
- **Optional verification gate:** `EMAIL_VERIFICATION_REQUIRED=true` refuses every metered action for an unverified address with 403. It is off by default because no email delivery is configured.
- **Settings page:** `GET /me/entitlements` returns the limits and today's use.

**Paid credits:**

- `user_limits.reserve_paid_credits(user_id, units)` / `release_paid_credits` keep an atomic per-organization ledger that fails closed.
- `user_limits.paid_credit_cap(user_id)` returns the plan cap.
- **Not wired yet.** The owner of `web_research.py` should call one of these next to `reserve_pair` (for example, take the per-user share as `min(user_daily_share, paid_credit_cap)`). Until then, plan credits are reported but not enforced on provider calls.

## 3. Billing scaffolding (test mode only)

### Subscription states

The state lives in `organization_plans.status`:

```
(none) ─► trialing ─► active ─► past_due ─► canceled
   └────────────────► active ◄── past_due
canceled ─► trialing | active        (resubscribe)
```

`billing.TRANSITIONS` is the single table of allowed moves. A plan change
without a status change is also allowed. Anything else returns 409.

### Webhook: `POST /hooks/billing/webhook`

The webhook is exempt from CSRF and authenticates by signature only.

- **Configuration.** The secret is `BILLING_WEBHOOK_SECRET`, read from the environment. Without it, every call gets **503** and nothing is read.
- **Signature header.** `X-Billing-Signature: t=<unix seconds>,v1=<hex>`.
  - `hex` = HMAC-SHA256(secret, `"<t>." + raw body`).
  - The timestamp must be within 300 s.
  - The comparison is constant-time.
  - A bad signature gets 401.
- **Test mode only.** The body must say `"livemode": false`. Anything else gets **422**.
- **Event body:**

  ```json
  {"id": "evt_…", "type": "subscription.activated", "livemode": false,
   "data": {"organization_id": "<uuid>", "plan": "pro",
            "customer_id": "cus_test", "subscription_id": "sub_test",
            "current_period_end": 1767225600}}
  ```

  `type` is one of:
  - `subscription.trialing`
  - `subscription.activated`
  - `subscription.past_due`
  - `subscription.canceled`
  - `subscription.updated` (takes `data.status`)
- **Idempotency.** Each `(provider, event id)` is stored once in `billing_events`. A replay returns `{"duplicate": true}` and changes nothing.
- **Rejected transitions.** An illegal transition is recorded as `rejected: …` and answered with 200, so the provider does not retry it.

### Admin test transition

`POST /admin/billing/test-transition {organization_id, status, plan?}` is for
the platform admin only. It uses the same rules and touches no provider.
`GET /admin/billing/plans` lists the plans and whether the webhook is
configured.

### Not activated: needed before anything is live

1. Choose a provider.
2. Map its events and signature scheme onto `billing.py`. Keep the raw-body HMAC check and the replay window.
3. Approve the legal pages and the subprocessor list (see `docs/commercial-readiness-audit-2026-12-03.md`).
4. Load live keys only from a secrets manager, never from the repository or `.env` in git.
5. Decide whether `past_due` keeps plan limits, and for how long.
6. Add prices. They are deliberately not stored.

## 4. Account security

### Email

There is **no delivery**: no SMTP and no provider. Messages go to
`email_outbox` and expire with their link. Two viewers exist:

- `GET /auth/dev/outbox` works only with `DEV_AUTH_ENABLED`, which production refuses.
- `GET /admin/email-outbox` is for the platform admin.

Until a provider is wired into `email_outbox.queue`, an operator relays links
by hand, as with the existing admin reset link.

### Verification

- New sign-ups start unverified, and the sign-up writes a verification link (24 h, single use, stored as a SHA-256) to the outbox.
- Accounts that existed before 0074 are marked verified with source `grandfathered`.
- Endpoints:
  - `GET /auth/verification`
  - `POST /auth/verify-email/request`, rate-limited to 3 per address per hour and 10 per IP per hour, plus a database check
  - `POST /auth/verify-email/confirm` (no session needed). It fails if the address changed since the link was sent.
- A platform admin can mark an address verified: `POST /admin/users/{id}/verify-email`.

### Forgot password

`POST /auth/forgot-password` gives the same answer whether or not the address
has an account. It is rate-limited the same way. The link:

- lasts 1 h and works once
- invalidates every other open link for the account when it is used
- signs out every session
- proves the address, which marks it verified

Pages: `/reset` (request a link or set a new password) and `/verify`.

### Sessions

Each session now carries:

- a non-secret `id`
- `last_seen_at`, refreshed at most every 5 minutes inside the same query that authenticates the request
- the user agent, truncated to 200 characters
- the client **network**, not the address (IPv4 /24, IPv6 /48)

Endpoints:

- `GET /auth/sessions`
- `POST /auth/sessions/{id}/revoke`, owner-scoped
- `POST /auth/sessions/revoke-others`

In Settings this appears under Security.

### Privacy

- **Export.** `GET /account/export` now also includes organizations and session metadata. It never includes tokens or hashes.
- **Delete.** `POST /account/delete`, or `DELETE /account` with a JSON body.
  - Requires the current password. An account without one (development sign-in) types `delete my account` instead.
  - Refused (409) while the user is the last owner of a team organization that has other members.
  - Removes the personal organization and any team organization the user alone made up.

### Backups

`scripts/backup.sh`:

- **Connection.** The DB URL is never on a command line. A helper writes the password to a private `PGPASSFILE` (mode 600, removed on exit), and `pg_dump` receives only the non-secret libpq variables. `PGSERVICE` is also supported.
- **Encryption.** With `BACKUP_AGE_RECIPIENT` (age) or `BACKUP_GPG_RECIPIENT` (gpg), the backup is encrypted. `BACKUP_REQUIRE_ENCRYPTION=1` refuses to write a plain backup.
- **Output.** Every file has a `.sha256` and is written with `umask 077`. `BACKUP_KEEP=N` prunes older backups.

`scripts/restore_drill.sh [file]`:

- **Target.** Restores only into a new, uniquely named database inside the isolated test Postgres (`clipdesk-test-db-1`). It refuses any container without "test" in its name and never reads a database URL.
- **Steps:**
  1. Verify the checksum.
  2. Decrypt.
  3. Restore with `ON_ERROR_STOP`.
  4. Check the core tables and migrations.
  5. Time it.
  6. Drop the drill database.
- **Log.** One line per drill goes to `backups/restore-drill.log`.
