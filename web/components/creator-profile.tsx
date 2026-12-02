"use client";

import { useCallback, useEffect, useState } from "react";
import { api, type Channel, type CreatorProfile } from "@/lib/api";
import {
  Badge,
  Button,
  Card,
  Field,
  Input,
  Notice,
  useToast,
} from "@/components/ui";
import { Section } from "@/components/work";

const FORMATS = ["youtube_long", "youtube_shorts", "tiktok", "instagram_reels", "youtube_live"];
const LANGUAGES = ["en", "ur", "ur-Latn"];

function split(value: string): string[] {
  return value.split(",").map((item) => item.trim()).filter(Boolean);
}

/** The API may return a provenance-wrapped or plain value; only arrays join. */
function asArray(value: unknown): string[] {
  return Array.isArray(value) ? value.map(String) : [];
}

export function CreatorProfile() {
  const toast = useToast();
  const [profile, setProfile] = useState<CreatorProfile | null>(null);
  const [channels, setChannels] = useState<Channel[]>([]);
  const [oauthConfigured, setOauthConfigured] = useState(false);
  const [ref, setRef] = useState("");
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const [p, c] = await Promise.all([api.profile(), api.channels()]);
      setProfile(p.profile);
      setChannels(c.items);
      setOauthConfigured(c.oauth_configured);
    } catch (e) {
      setNotice(e instanceof Error ? e.message : "Could not load the creator profile");
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  async function save(event: React.FormEvent) {
    event.preventDefault();
    if (!profile) return;
    setBusy(true);
    setNotice(null);
    try {
      const saved = await api.saveProfile({
        display_name: profile.display_name,
        expertise: split(asArray(profile.expertise).join(", ")),
        interests: split(asArray(profile.interests).join(", ")),
        audience: profile.audience,
        language: profile.language,
        region: profile.region,
        goals: split(asArray(profile.goals).join(", ")),
        preferred_formats: profile.preferred_formats,
        weekly_recording_minutes: profile.weekly_recording_minutes,
        avoid_topics: split(asArray(profile.avoid_topics).join(", ")),
        research_timezone: profile.research_timezone,
        research_hour: profile.research_hour,
        daily_research_enabled: profile.daily_research_enabled,
      });
      setProfile(saved.profile);
      toast("Profile saved", "success");
    } catch (e) {
      setNotice(e instanceof Error ? e.message : "Save failed");
    } finally {
      setBusy(false);
    }
  }

  async function attach() {
    if (!ref.trim()) return;
    setBusy(true);
    setNotice(null);
    try {
      await api.attachChannel(ref.trim());
      setRef("");
      await load();
      toast("Channel attached", "success");
    } catch (e) {
      setNotice(e instanceof Error ? e.message : "Could not attach the channel");
    } finally {
      setBusy(false);
    }
  }

  async function connect(channel: Channel) {
    setNotice(null);
    try {
      const { url } = await api.connectUrl(channel.id);
      window.open(url, "_blank", "noopener");
    } catch (e) {
      setNotice(e instanceof Error ? e.message : "Verified connection is unavailable");
    }
  }

  async function disconnect(channel: Channel) {
    setBusy(true);
    try {
      await api.disconnectChannel(channel.id);
      await load();
    } catch (e) {
      setNotice(e instanceof Error ? e.message : "Disconnect failed");
    } finally {
      setBusy(false);
    }
  }

  async function remove(channel: Channel) {
    if (!window.confirm(
      `Delete "${channel.display_name ?? channel.handle ?? "this channel"}"? This also revokes its connected account and cannot be undone.`,
    )) return;
    setBusy(true);
    try {
      await api.deleteChannel(channel.id);
      await load();
    } catch (e) {
      setNotice(e instanceof Error ? e.message : "Delete failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Section title="Creator profile and channels">
      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <form onSubmit={save} className="flex flex-col gap-3">
            {notice ? <Notice tone="warn">{notice}</Notice> : null}
            <Field label="Display name">
              <Input
                value={profile?.display_name ?? ""}
                onChange={(e) => setProfile({ ...profile!, display_name: e.target.value })}
              />
            </Field>
            <div className="grid gap-3 sm:grid-cols-2">
              <Field label="Expertise (comma separated)">
                <Input
                  value={asArray(profile?.expertise).join(", ") ?? ""}
                  onChange={(e) =>
                    setProfile({ ...profile!, expertise: split(e.target.value) })
                  }
                />
              </Field>
              <Field label="Interests (comma separated)">
                <Input
                  value={asArray(profile?.interests).join(", ") ?? ""}
                  onChange={(e) =>
                    setProfile({ ...profile!, interests: split(e.target.value) })
                  }
                />
              </Field>
            </div>
            <Field label="Audience">
              <Input
                value={profile?.audience ?? ""}
                onChange={(e) => setProfile({ ...profile!, audience: e.target.value })}
              />
            </Field>
            <div className="grid gap-3 sm:grid-cols-2">
              <Field label="Language">
                <Input
                  value={profile?.language ?? "en"}
                  onChange={(e) => setProfile({ ...profile!, language: e.target.value })}
                  placeholder="en, ur, ur-Latn"
                />
              </Field>
              <Field label="Region">
                <Input
                  value={profile?.region ?? ""}
                  onChange={(e) => setProfile({ ...profile!, region: e.target.value })}
                />
              </Field>
            </div>
            <Field label="Topics to avoid">
              <Input
                value={asArray(profile?.avoid_topics).join(", ") ?? ""}
                onChange={(e) =>
                  setProfile({ ...profile!, avoid_topics: split(e.target.value) })
                }
              />
            </Field>
            <div className="grid gap-3 sm:grid-cols-2">
              <Field label="Daily research timezone">
                <Input
                  value={profile?.research_timezone ?? "UTC"}
                  onChange={(e) =>
                    setProfile({ ...profile!, research_timezone: e.target.value })
                  }
                />
              </Field>
              <Field label="Preferred research hour (0-23)">
                <Input
                  type="number"
                  min={0}
                  max={23}
                  value={profile?.research_hour ?? 9}
                  onChange={(e) =>
                    setProfile({ ...profile!, research_hour: Number(e.target.value) })
                  }
                />
              </Field>
            </div>
            <label className="flex items-center gap-2 text-sm">
              <input
                type="checkbox"
                checked={profile?.daily_research_enabled ?? false}
                onChange={(e) =>
                  setProfile({ ...profile!, daily_research_enabled: e.target.checked })
                }
              />
              Run daily research when the machine is on
            </label>
            <div className="flex flex-wrap gap-1">
              {FORMATS.map((format) => (
                <button
                  type="button"
                  key={format}
                  onClick={() => {
                    const current = new Set(profile?.preferred_formats ?? []);
                    current.has(format) ? current.delete(format) : current.add(format);
                    setProfile({ ...profile!, preferred_formats: [...current] });
                  }}
                  className={`rounded-sm px-2 py-1 font-mono text-[10px] uppercase tracking-[0.14em] ${
                    profile?.preferred_formats.includes(format)
                      ? "bg-accent-soft text-accent"
                      : "bg-surface-2 text-muted"
                  }`}
                >
                  {format}
                </button>
              ))}
            </div>
            <Button type="submit" disabled={busy || !profile} className="self-start">
              Save profile
            </Button>
          </form>
        </Card>

        <Card className="flex flex-col gap-4">
          <h3 className="text-sm font-semibold">Channels</h3>
          <div className="flex gap-2">
            <Input
              value={ref}
              onChange={(e) => setRef(e.target.value)}
              placeholder="@handle, channel link or UC… id"
            />
            <Button onClick={attach} disabled={busy || !ref.trim()}>
              Attach
            </Button>
          </div>
          {!oauthConfigured ? (
            <Notice tone="info">
              Verified connection is not configured (no YouTube OAuth client). Public
              reference works without it.
            </Notice>
          ) : null}
          <ul className="flex flex-col gap-2">
            {channels.map((channel) => (
              <li key={channel.id} className="rounded-md bg-surface-2 p-3 ring-surface">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <p className="text-sm font-medium">
                      {channel.display_name || channel.handle || channel.channel_ref}
                    </p>
                    <p className="font-mono text-[10px] text-muted">
                      {channel.handle || channel.channel_ref}
                      {channel.subscribers != null ? ` · ${channel.subscribers} subscribers` : ""}
                    </p>
                  </div>
                  <Badge tone={channel.verified_ownership ? "success" : "muted"}>
                    {channel.verified_ownership ? "verified" : "public reference"}
                  </Badge>
                </div>
                <div className="mt-2 flex flex-wrap gap-2">
                  {!channel.verified_ownership ? (
                    <Button size="sm" variant="outline" onClick={() => connect(channel)}>
                      Verify ownership
                    </Button>
                  ) : (
                    <Button size="sm" variant="outline" onClick={() => disconnect(channel)}>
                      Disconnect
                    </Button>
                  )}
                  <Button size="sm" variant="ghost" onClick={() => remove(channel)}>
                    Remove
                  </Button>
                </div>
              </li>
            ))}
            {!channels.length ? (
              <li className="text-sm text-muted">No channels attached yet.</li>
            ) : null}
          </ul>
        </Card>
      </div>
    </Section>
  );
}
