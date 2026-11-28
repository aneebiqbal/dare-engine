-- Creator intelligence: persistent video ideas, versioned scripts and claims.
--
-- Research results used to live only inside research_runs.result. A JSON blob
-- cannot be opened, edited, approved or versioned, so qualified opportunities
-- become first-class rows. A script edit never discards history: every accepted
-- version is immutable and the idea points at the current one.
CREATE TABLE IF NOT EXISTS video_ideas (
    id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    topic_id          uuid REFERENCES topics(id) ON DELETE SET NULL,
    run_id            uuid REFERENCES research_runs(id) ON DELETE SET NULL,
    fingerprint       text NOT NULL UNIQUE,
    title             text NOT NULL,
    angle             text NOT NULL,
    audience          text NOT NULL,
    why_now           text NOT NULL,
    hook              text NOT NULL,
    promise           text NOT NULL,
    platform          text NOT NULL DEFAULT 'youtube_long',
    duration_seconds  integer,
    language          text,
    production_effort text,
    thumbnail_concept text,
    alternative_titles jsonb NOT NULL DEFAULT '[]',
    sources           jsonb NOT NULL DEFAULT '[]',
    editorial         jsonb NOT NULL DEFAULT '{}',
    rules_applied     jsonb NOT NULL DEFAULT '[]',
    claims            jsonb NOT NULL DEFAULT '[]',
    script            jsonb,
    status            text NOT NULL DEFAULT 'candidate',
    current_version   integer NOT NULL DEFAULT 0,
    edited_fields     text[] NOT NULL DEFAULT '{}',
    created_at        timestamptz NOT NULL DEFAULT now(),
    updated_at        timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS video_ideas_topic_idx ON video_ideas (topic_id, updated_at DESC);
CREATE INDEX IF NOT EXISTS video_ideas_status_idx ON video_ideas (status, updated_at DESC);

CREATE TABLE IF NOT EXISTS video_idea_versions (
    id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    idea_id    uuid NOT NULL REFERENCES video_ideas(id) ON DELETE CASCADE,
    version    integer NOT NULL,
    script     jsonb NOT NULL,
    claims     jsonb NOT NULL,
    edit_note  text,
    edited_by  uuid,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (idea_id, version)
);

-- Creator profiles and attached channels. Personalisation must work from a
-- creator-supplied profile alone; a channel connection is optional.
CREATE TABLE IF NOT EXISTS creator_profiles (
    id                         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id                    uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    display_name               text,
    expertise                  text[] NOT NULL DEFAULT '{}',
    interests                  text[] NOT NULL DEFAULT '{}',
    audience                   text,
    language                   text NOT NULL DEFAULT 'en',
    region                     text,
    goals                      text[] NOT NULL DEFAULT '{}',
    preferred_formats          text[] NOT NULL DEFAULT '{}',
    production_resources       jsonb NOT NULL DEFAULT '{}',
    weekly_recording_minutes   integer,
    avoid_topics               text[] NOT NULL DEFAULT '{}',
    research_timezone          text NOT NULL DEFAULT 'UTC',
    research_hour              smallint NOT NULL DEFAULT 9,
    daily_research_enabled     boolean NOT NULL DEFAULT false,
    created_at                 timestamptz NOT NULL DEFAULT now(),
    updated_at                 timestamptz NOT NULL DEFAULT now(),
    UNIQUE (user_id)
);

CREATE TABLE IF NOT EXISTS creator_channels (
    id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    profile_id        uuid NOT NULL REFERENCES creator_profiles(id) ON DELETE CASCADE,
    platform          text NOT NULL DEFAULT 'youtube',
    channel_ref       text NOT NULL,
    resolved_handle   text,
    resolved_id       text,
    display_name      text,
    avatar_url        text,
    subscriber_count  bigint,
    connection_method text NOT NULL DEFAULT 'public_reference',
    verified_ownership boolean NOT NULL DEFAULT false,
    access_token_enc  text,
    refresh_token_enc text,
    token_expires_at  timestamptz,
    scopes            text[] NOT NULL DEFAULT '{}',
    created_at        timestamptz NOT NULL DEFAULT now(),
    updated_at        timestamptz NOT NULL DEFAULT now(),
    UNIQUE (profile_id, platform, channel_ref)
);
CREATE INDEX IF NOT EXISTS creator_channels_profile_idx ON creator_channels (profile_id);

-- One-time OAuth state. Holds the PKCE verifier until the callback redeems it;
-- rows expire and are deleted on use. No state means no silent authorization.
CREATE TABLE IF NOT EXISTS oauth_states (
    state         text PRIMARY KEY,
    channel_id    uuid NOT NULL REFERENCES creator_channels(id) ON DELETE CASCADE,
    code_verifier text NOT NULL,
    redirect_uri  text NOT NULL,
    expires_at    timestamptz NOT NULL,
    created_at    timestamptz NOT NULL DEFAULT now()
);
