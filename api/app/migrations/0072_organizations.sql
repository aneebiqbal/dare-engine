-- Organizations: the tenant boundary (additive, idempotent).
--
-- Before this migration "workspace" meant the whole database (see 0059): a
-- shared device could claim every account's jobs. From here on:
--
--   organizations          one row per tenant. A personal organization has
--                          personal_owner_id set (exactly one per user); a team
--                          organization has it NULL.
--   organization_members   who belongs, with role owner | admin | member.
--   users.active_organization_id
--                          the organization the user is working in (settings,
--                          plan and sharing default to it).
--   worker_devices.organization_id
--                          the ONE organization a shared device serves. A shared
--                          device claims only jobs whose owner is a member of
--                          this organization (worker_protocol.claim_jobs).
--
-- Backfill: every existing user gets a personal organization and is its owner.
-- Re-running this file changes nothing: every statement is guarded by IF NOT
-- EXISTS / ON CONFLICT / IS NULL.
--
-- Not changed here: users.role = 'admin' stays the platform superadmin and is
-- global (it is not an organization role). See docs/billing.md and
-- docs/architecture-overview.md.

CREATE TABLE IF NOT EXISTS organizations (
    id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    name              text NOT NULL,
    -- Set only for a personal organization; deleting the user deletes it.
    personal_owner_id uuid UNIQUE REFERENCES users(id) ON DELETE CASCADE,
    created_by        uuid REFERENCES users(id) ON DELETE SET NULL,
    created_at        timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS organization_members (
    organization_id uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    user_id         uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    role            text NOT NULL DEFAULT 'member',
    created_at      timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (organization_id, user_id)
);
CREATE INDEX IF NOT EXISTS organization_members_user_idx
    ON organization_members (user_id);
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'organization_members_role_check'
    ) THEN
        ALTER TABLE organization_members ADD CONSTRAINT organization_members_role_check
            CHECK (role IN ('owner', 'admin', 'member'));
    END IF;
END $$;

-- Consent-based membership: an org owner/admin invites by email; only the
-- invited account can accept. The token is stored as a SHA-256 hash.
CREATE TABLE IF NOT EXISTS organization_invites (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    email           text NOT NULL,
    role            text NOT NULL DEFAULT 'member',
    token_hash      text NOT NULL UNIQUE,
    invited_by      uuid REFERENCES users(id) ON DELETE SET NULL,
    created_at      timestamptz NOT NULL DEFAULT now(),
    expires_at      timestamptz NOT NULL DEFAULT now() + interval '7 days',
    accepted_by     uuid REFERENCES users(id) ON DELETE SET NULL,
    accepted_at     timestamptz,
    revoked_at      timestamptz
);
CREATE INDEX IF NOT EXISTS organization_invites_org_idx
    ON organization_invites (organization_id, created_at DESC);

ALTER TABLE users ADD COLUMN IF NOT EXISTS active_organization_id uuid
    REFERENCES organizations(id) ON DELETE SET NULL;
ALTER TABLE worker_devices ADD COLUMN IF NOT EXISTS organization_id uuid
    REFERENCES organizations(id) ON DELETE SET NULL;

-- --- backfill: one personal organization per existing user ----------------
INSERT INTO organizations (name, personal_owner_id, created_by)
SELECT left(COALESCE(NULLIF(btrim(u.display_name), ''),
                     NULLIF(split_part(COALESCE(u.email, ''), '@', 1), ''),
                     'Personal'), 60) || ' (personal)',
       u.id, u.id
  FROM users u
 WHERE NOT EXISTS (SELECT 1 FROM organizations o WHERE o.personal_owner_id = u.id)
ON CONFLICT (personal_owner_id) DO NOTHING;

INSERT INTO organization_members (organization_id, user_id, role)
SELECT o.id, o.personal_owner_id, 'owner'
  FROM organizations o
 WHERE o.personal_owner_id IS NOT NULL
ON CONFLICT (organization_id, user_id) DO NOTHING;

UPDATE users u SET active_organization_id = o.id
  FROM organizations o
 WHERE o.personal_owner_id = u.id AND u.active_organization_id IS NULL;

-- A device that was already shared keeps serving exactly its owner's personal
-- organization (until the owner invites teammates into it or shares it with a
-- team organization). It no longer serves every account in the database.
UPDATE worker_devices d SET organization_id = o.id
  FROM organizations o
 WHERE d.shared AND d.organization_id IS NULL AND o.personal_owner_id = d.user_id;
