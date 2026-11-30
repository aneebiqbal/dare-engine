"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useMemo, useState } from "react";
import {
  api,
  type Channel,
  type ChannelPersona,
  type ChannelStrategy,
  type TopicRun,
  type VideoIdea,
} from "@/lib/api";
import {
  Badge,
  Button,
  Card,
  EmptyState,
  Field,
  Input,
  Notice,
  PageState,
  Select,
  Textarea,
  useToast,
} from "@/components/ui";
import { Section, StatusBadge, WorkHeader } from "./work";

const PLATFORMS = ["youtube"];
const LEVELS = ["beginner", "intermediate", "advanced", "mixed"];
const FORMATS = ["youtube_long", "youtube_shorts", "youtube_live"];

function split(value: string): string[] {
  return value.split(",").map((s) => s.trim()).filter(Boolean);
}

type FormState = {
  display_name: string;
  platform: string;
  channel_ref: string;
  niche: string;
  audience: string;
  audience_level: string;
  language: string;
  region: string;
  expertise: string;
  interests: string;
  point_of_view: string;
  equipment: string;
  format: string;
  time_availability: string;
  content_pillars: string;
  exclusions: string;
  goals: string;
  positioning: string;
  cadence: string;
  differentiators: string;
};

const EMPTY: FormState = {
  display_name: "", platform: "youtube", channel_ref: "", niche: "",
  audience: "", audience_level: "mixed", language: "en", region: "",
  expertise: "", interests: "", point_of_view: "", equipment: "",
  format: "youtube_long", time_availability: "", content_pillars: "",
  exclusions: "", goals: "", positioning: "", cadence: "",
  differentiators: "",
};

function personaFrom(form: FormState): ChannelPersona {
  return {
    niche: form.niche.trim(),
    audience: form.audience.trim(),
    audience_level: form.audience_level,
    language: form.language.trim() || "en",
    region: form.region.trim(),
    expertise: split(form.expertise),
    interests: split(form.interests),
    point_of_view: form.point_of_view.trim(),
    equipment: form.equipment.trim(),
    format: form.format,
    time_availability: form.time_availability.trim(),
    content_pillars: split(form.content_pillars),
    exclusions: split(form.exclusions),
    goals: split(form.goals),
  };
}

function strategyFrom(form: FormState): ChannelStrategy {
  return {
    positioning: form.positioning.trim(),
    content_pillars: split(form.content_pillars),
    cadence: form.cadence.trim(),
    differentiators: split(form.differentiators),
    goals: split(form.goals),
  };
}

function formFrom(channel: Channel): FormState {
  const p = channel.persona || {};
  const s = channel.strategy || {};
  const list = (v: unknown) => (Array.isArray(v) ? v.join(", ") : "");
  return {
    ...EMPTY,
    display_name: channel.display_name || channel.channel_ref || "",
    platform: channel.platform || "youtube",
    channel_ref: channel.connection_method === "public_reference" ? channel.channel_ref : "",
    niche: p.niche || "",
    audience: p.audience || "",
    audience_level: p.audience_level || "mixed",
    language: p.language || "en",
    region: p.region || "",
    expertise: list(p.expertise),
    interests: list(p.interests),
    point_of_view: p.point_of_view || "",
    equipment: p.equipment || "",
    format: p.format || "youtube_long",
    time_availability: p.time_availability || "",
    content_pillars: list(p.content_pillars || s.content_pillars),
    exclusions: list(p.exclusions),
    goals: list(p.goals || s.goals),
    positioning: s.positioning || "",
    cadence: s.cadence || "",
    differentiators: list(s.differentiators),
  };
}

function PersonaSummary({ channel }: { channel: Channel }) {
  const p = channel.persona || {};
  const bits: string[] = [];
  if (p.niche) bits.push(p.niche);
  if (p.audience) bits.push(`${p.audience}${p.audience_level ? ` · ${p.audience_level}` : ""}`);
  if (p.expertise?.length) bits.push(p.expertise.join(", "));
  if (p.content_pillars?.length) bits.push(`pillars: ${p.content_pillars.join(", ")}`);
  if (p.point_of_view) bits.push(`POV: ${p.point_of_view}`);
  const strategy = channel.strategy || {};
  if (strategy.positioning) bits.push(`strategy: ${strategy.positioning}`);
  if (!bits.length) return <span className="text-xs text-muted">No persona or strategy saved yet.</span>;
  return (
    <span className="text-xs text-muted">
      {bits.slice(0, 4).join(" · ")}
      {bits.length > 4 ? ` · +${bits.length - 4} more` : ""}
    </span>
  );
}

export function ChannelsList() {
  const [channels, setChannels] = useState<Channel[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setChannels((await api.channels()).items);
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not load channels");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  return (
    <div className="flex flex-col gap-6" data-tour="channels-page">
      <WorkHeader
        eyebrow="Workspace"
        title="Channels"
        status={loading ? "idle" : channels.length ? "done" : "needs"}
        actions={
          <Link
            href="/channels/new"
            className="inline-flex items-center rounded-md bg-accent px-4 py-2 text-sm font-medium text-accent-ink transition hover:opacity-90"
          >
            Add channel
          </Link>
        }
      />
      <PageState
        loading={loading}
        error={error}
        empty={!loading && channels.length === 0}
        emptyTitle="No channels yet"
        emptyBody="Add a channel to get a daily, evidence-backed answer to what you should create."
        emptyAction={
          <Link href="/channels/new" className="text-sm text-accent hover:underline">
            Add your first channel
          </Link>
        }
      >
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {channels.map((channel) => (
            <Card key={channel.id} className="flex flex-col gap-3">
              <div className="flex items-start justify-between gap-2">
                <div className="min-w-0">
                  <h3 className="truncate text-base font-medium leading-snug">
                    <Link href={`/channels/${channel.id}`} className="hover:text-accent">
                      {channel.display_name || channel.handle || channel.channel_ref}
                    </Link>
                  </h3>
                  <p className="font-mono text-[10px] text-muted">
                    {channel.platform}
                    {channel.handle ? ` · ${channel.handle}` : ""}
                    {channel.subscribers != null ? ` · ${channel.subscribers} subscribers` : ""}
                  </p>
                </div>
                <Badge tone={channel.verified_ownership ? "success" : "muted"}>
                  {channel.verified_ownership ? "verified" : channel.connection_method}
                </Badge>
              </div>
              <PersonaSummary channel={channel} />
              <div className="mt-auto flex flex-wrap gap-2 border-t border-border pt-3">
                <Link href={`/channels/${channel.id}`} className="text-sm text-accent hover:underline">
                  Open channel
                </Link>
                <Link href={`/channels/new?channel=${channel.id}`} className="text-sm text-muted hover:text-text">
                  Edit persona
                </Link>
                <Link href={`/create?channel=${channel.id}`} className="text-sm text-muted hover:text-text">
                  Research
                </Link>
              </div>
            </Card>
          ))}
        </div>
      </PageState>
    </div>
  );
}

export function ChannelNew() {
  const router = useRouter();
  const params = useSearchParams();
  const editingId = params.get("channel") || "";
  const [form, setForm] = useState<FormState>({ ...EMPTY });
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [loading, setLoading] = useState(Boolean(editingId));
  const toast = useToast();

  useEffect(() => {
    if (!editingId) return;
    api
      .channels()
      .then((res) => {
        const channel = res.items.find((c) => c.id === editingId);
        if (channel) setForm(formFrom(channel));
      })
      .catch((e) => setNotice(e instanceof Error ? e.message : "Could not load the channel"))
      .finally(() => setLoading(false));
  }, [editingId]);

  async function save(event: React.FormEvent) {
    event.preventDefault();
    if (!form.display_name.trim()) {
      setNotice("A channel name is required.");
      return;
    }
    setBusy(true);
    setNotice(null);
    try {
      const persona = personaFrom(form);
      const strategy = strategyFrom(form);
      const channel = editingId
        ? await api.updateChannel(editingId, { persona, strategy })
        : await api.createChannel({
            display_name: form.display_name.trim(),
            platform: form.platform,
            channel_ref: form.channel_ref.trim() || undefined,
            persona,
            strategy,
          });
      toast(editingId ? "Channel updated" : "Channel created", "success");
      router.push(`/channels/${channel.id}`);
    } catch (e) {
      setNotice(e instanceof Error ? e.message : "Could not save the channel");
    } finally {
      setBusy(false);
    }
  }

  const set = (key: keyof FormState) => (value: string) =>
    setForm((prev) => ({ ...prev, [key]: value }));

  return (
    <div className="flex flex-col gap-6">
      <WorkHeader
        eyebrow="Workspace"
        title={editingId ? "Channel persona and strategy" : "Add a channel"}
        status={loading ? "idle" : "needs"}
        actions={
          <Link href="/channels" className="text-sm text-muted hover:text-text">
            All channels
          </Link>
        }
      />
      <PageState loading={loading} error={null} empty={false}>
        <form onSubmit={save} className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
          <div className="flex flex-col gap-6">
            <Section title="Channel">
              <Card className="flex flex-col gap-3">
                {notice ? <Notice tone="warn">{notice}</Notice> : null}
                <Field label="Channel name" hint="Your own name for it. Unknown is fine; you can change it later.">
                  <Input
                    value={form.display_name}
                    onChange={(e) => set("display_name")(e.target.value)}
                    placeholder="e.g. Pindi Coding Club"
                  />
                </Field>
                <div className="grid gap-3 sm:grid-cols-2">
                  <Field label="Platform">
                    <Select value={form.platform} onChange={(e) => set("platform")(e.target.value)}>
                      {PLATFORMS.map((p) => <option key={p} value={p}>{p}</option>)}
                    </Select>
                  </Field>
                  <Field label="Public reference (optional)" hint="A handle, link or UC… id. Leave empty for a planned channel.">
                    <Input
                      value={form.channel_ref}
                      onChange={(e) => set("channel_ref")(e.target.value)}
                      placeholder="@handle or youtube.com/channel/UC…"
                    />
                  </Field>
                </div>
              </Card>
            </Section>

            <Section title="Audience">
              <Card className="flex flex-col gap-3">
                <Field label="Niche">
                  <Input value={form.niche} onChange={(e) => set("niche")(e.target.value)} placeholder="Python education for Urdu-speaking beginners" />
                </Field>
                <div className="grid gap-3 sm:grid-cols-2">
                  <Field label="Audience">
                    <Input value={form.audience} onChange={(e) => set("audience")(e.target.value)} placeholder="Students and junior developers" />
                  </Field>
                  <Field label="Audience level">
                    <Select value={form.audience_level} onChange={(e) => set("audience_level")(e.target.value)}>
                      {LEVELS.map((l) => <option key={l} value={l}>{l}</option>)}
                    </Select>
                  </Field>
                </div>
                <div className="grid gap-3 sm:grid-cols-2">
                  <Field label="Language">
                    <Input value={form.language} onChange={(e) => set("language")(e.target.value)} placeholder="en, ur, ur-Latn" />
                  </Field>
                  <Field label="Region">
                    <Input value={form.region} onChange={(e) => set("region")(e.target.value)} placeholder="Pakistan" />
                  </Field>
                </div>
              </Card>
            </Section>

            <Section title="Creator">
              <Card className="flex flex-col gap-3">
                <div className="grid gap-3 sm:grid-cols-2">
                  <Field label="Expertise (comma separated)">
                    <Input value={form.expertise} onChange={(e) => set("expertise")(e.target.value)} placeholder="Django, data analysis" />
                  </Field>
                  <Field label="Interests (comma separated)">
                    <Input value={form.interests} onChange={(e) => set("interests")(e.target.value)} placeholder="Open source, teaching" />
                  </Field>
                </div>
                <Field label="Original point of view">
                  <Textarea value={form.point_of_view} onChange={(e) => set("point_of_view")(e.target.value)} placeholder="What do you believe that most channels in this niche do not say?" />
                </Field>
                <div className="grid gap-3 sm:grid-cols-2">
                  <Field label="Equipment">
                    <Input value={form.equipment} onChange={(e) => set("equipment")(e.target.value)} placeholder="Phone, microphone, screen recorder" />
                  </Field>
                  <Field label="Format">
                    <Select value={form.format} onChange={(e) => set("format")(e.target.value)}>
                      {FORMATS.map((f) => <option key={f} value={f}>{f}</option>)}
                    </Select>
                  </Field>
                </div>
                <Field label="Time available">
                  <Input value={form.time_availability} onChange={(e) => set("time_availability")(e.target.value)} placeholder="e.g. 4 hours a week, evenings" />
                </Field>
              </Card>
            </Section>
          </div>

          <div className="flex flex-col gap-6">
            <Section title="Strategy">
              <Card className="flex flex-col gap-3">
                <Field label="Positioning">
                  <Textarea value={form.positioning} onChange={(e) => set("positioning")(e.target.value)} placeholder="The angle this channel owns, in one or two sentences." />
                </Field>
                <Field label="Content pillars (comma separated)">
                  <Input value={form.content_pillars} onChange={(e) => set("content_pillars")(e.target.value)} placeholder="Beginner tutorials, project walkthroughs, career advice" />
                </Field>
                <div className="grid gap-3 sm:grid-cols-2">
                  <Field label="Cadence">
                    <Input value={form.cadence} onChange={(e) => set("cadence")(e.target.value)} placeholder="Two long-form videos a week" />
                  </Field>
                  <Field label="Differentiators (comma separated)">
                    <Input value={form.differentiators} onChange={(e) => set("differentiators")(e.target.value)} placeholder="Real code, Urdu explanation" />
                  </Field>
                </div>
                <Field label="Goals (comma separated)">
                  <Input value={form.goals} onChange={(e) => set("goals")(e.target.value)} placeholder="Grow to 10k, launch a course" />
                </Field>
                <Field label="Exclusions (comma separated)" hint="Topics or formats this channel will not do.">
                  <Input value={form.exclusions} onChange={(e) => set("exclusions")(e.target.value)} placeholder="React tutorials, politics" />
                </Field>
              </Card>
            </Section>

            <Card className="flex flex-col gap-3">
              <h3 className="text-sm font-semibold">What happens next</h3>
              <p className="text-sm text-muted">
                Saving stores this persona and strategy as version 1 on the channel.
                Research reads them to qualify and write opportunities for this
                channel specifically. You can edit them any time; every save keeps
                the previous version.
              </p>
              <div className="flex flex-wrap gap-2">
                <Button type="submit" disabled={busy || !form.display_name.trim()}>
                  {editingId ? "Save new versions" : "Create channel"}
                </Button>
                <Link href={editingId ? `/channels/${editingId}` : "/channels"}>
                  <Button type="button" variant="outline">Cancel</Button>
                </Link>
              </div>
            </Card>
          </div>
        </form>
      </PageState>
    </div>
  );
}

export function ChannelDetail({ channelId }: { channelId: string }) {
  const [channel, setChannel] = useState<Channel | null>(null);
  const [runs, setRuns] = useState<TopicRun[]>([]);
  const [ideas, setIdeas] = useState<VideoIdea[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([
      api.channels(),
      api.researchRuns(channelId),
      api.ideas(`?channel_id=${channelId}`),
    ])
      .then(([c, r, i]) => {
        setChannel(c.items.find((x) => x.id === channelId) ?? null);
        setRuns(r.items);
        setIdeas(i.items);
      })
      .catch((e) => setError(e instanceof Error ? e.message : "Could not load the channel"))
      .finally(() => setLoading(false));
  }, [channelId]);

  const latest = useMemo(() => runs.find((r) => r.status === "running") || runs[0] || null, [runs]);
  const candidates = ideas.filter((i) => i.status === "candidate");

  return (
    <div className="flex flex-col gap-6">
      <WorkHeader
        eyebrow="Workspace"
        title={channel?.display_name || "Channel"}
        status={latest?.status === "running" ? "running" : candidates.length ? "needs" : "idle"}
        actions={
          <div className="flex gap-2">
            <Link href={`/channels/new?channel=${channelId}`}>
              <Button variant="outline" size="sm">Edit persona and strategy</Button>
            </Link>
            <Link href={`/create?channel=${channelId}`}>
              <Button size="sm">Research this channel</Button>
            </Link>
          </div>
        }
      />
      <PageState
        loading={loading}
        error={error}
        empty={!loading && !channel}
        emptyTitle="Channel not found"
        emptyBody="It may have been removed."
      >
        {channel && (
          <>
            <div className="grid gap-4 lg:grid-cols-2">
              <Section title="Persona">
                <Card className="flex flex-col gap-2">
                  <div className="flex items-center gap-2">
                    <Badge tone="muted">v{channel.persona_version || 0}</Badge>
                    <span className="font-mono text-[10px] text-muted">
                      {channel.connection_method}
                      {channel.verified_ownership ? " · verified" : ""}
                    </span>
                  </div>
                  <PersonaSummary channel={channel} />
                  <dl className="grid gap-1 text-sm">
                    {Object.entries(channel.persona || {})
                      .filter(([, v]) => v !== undefined && v !== null && v !== "" && !(Array.isArray(v) && !v.length))
                      .map(([k, v]) => (
                        <div key={k} className="flex gap-2">
                          <dt className="w-32 shrink-0 text-muted">{k.replace(/_/g, " ")}</dt>
                          <dd>{Array.isArray(v) ? v.join(", ") : String(v)}</dd>
                        </div>
                      ))}
                  </dl>
                </Card>
              </Section>
              <Section title="Strategy">
                <Card className="flex flex-col gap-2">
                  <Badge tone="muted">v{channel.strategy_version || 0}</Badge>
                  <dl className="grid gap-1 text-sm">
                    {Object.entries(channel.strategy || {})
                      .filter(([, v]) => v !== undefined && v !== null && v !== "" && !(Array.isArray(v) && !v.length))
                      .map(([k, v]) => (
                        <div key={k} className="flex gap-2">
                          <dt className="w-32 shrink-0 text-muted">{k.replace(/_/g, " ")}</dt>
                          <dd>{Array.isArray(v) ? v.join(", ") : String(v)}</dd>
                        </div>
                      ))}
                  </dl>
                </Card>
              </Section>
            </div>

            <Section title="Research runs" count={runs.length}>
              <Card>
                {runs.length === 0 ? (
                  <p className="text-sm text-muted">No research has run for this channel yet.</p>
                ) : (
                  <ul className="flex flex-col gap-2">
                    {runs.slice(0, 8).map((run) => (
                      <li key={run.id} className="flex flex-wrap items-center gap-2 text-sm">
                        <StatusBadge status={run.status === "running" ? "running" : run.status === "failed" ? "failed" : run.status === "done" || run.status === "partially_completed" ? "done" : "idle"} />
                        <span className="text-muted">{run.stage ?? "queued"}</span>
                        <span className="font-mono text-[10px] text-muted">
                          {run.counters?.evidence ?? 0} evidence · {run.counters?.scripts ?? 0} scripts · {run.mode}
                        </span>
                        <span className="font-mono text-[10px] text-muted">{run.created_at?.slice(0, 16).replace("T", " ")}</span>
                      </li>
                    ))}
                  </ul>
                )}
              </Card>
            </Section>

            <Section title="Opportunities" count={candidates.length}>
              {candidates.length === 0 ? (
                <Card>
                  <EmptyState
                    title="No opportunities yet"
                    body="Run research for this channel to get evidence-backed opportunities."
                    action={
                      <Link href={`/create?channel=${channelId}`} className="text-sm text-accent hover:underline">
                        Open the research workspace
                      </Link>
                    }
                  />
                </Card>
              ) : (
                <div className="grid gap-3 md:grid-cols-2">
                  {candidates.map((idea) => (
                    <Card key={idea.id} className="flex flex-col gap-2">
                      <div className="flex items-start justify-between gap-2">
                        <h3 className="text-sm font-semibold leading-snug">{idea.title}</h3>
                        <Badge tone="muted">{idea.editorial?.score?.toFixed(0) ?? "—"}</Badge>
                      </div>
                      <p className="text-xs text-muted">{idea.angle}</p>
                      <div className="mt-auto flex gap-2 pt-2">
                        <Link href={`/create?channel=${channelId}&idea=${idea.id}`} className="text-sm text-accent hover:underline">
                          Open
                        </Link>
                      </div>
                    </Card>
                  ))}
                </div>
              )}
            </Section>
          </>
        )}
      </PageState>
    </div>
  );
}
