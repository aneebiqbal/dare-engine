"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import {
  api,
  type Channel,
  type ChannelPersona,
  type ChannelStrategy,
  type ReferenceChannel,
} from "@/lib/api";
import {
  CONNECTION_LABEL,
  ago,
  channelApi,
  compact,
  connectionOf,
  errorText,
  type ChannelFull,
} from "@/lib/channel-api";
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
import { Section, WorkHeader } from "./work";
import { Block, Go, Ledger, LedgerRow, PageHead } from "./dash/kit";
import { Mark, Status } from "@/components/ui";
import { dashboardApi, type DashboardChannel } from "@/lib/dashboard-api";
import { Avatar } from "./channel-chip";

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

/** Persona/strategy may be flat or `{ value, provenance }` from the wizard. */
function fieldValue(raw: unknown): unknown {
  if (raw && typeof raw === "object" && !Array.isArray(raw) && "value" in (raw as object)) {
    return (raw as { value: unknown }).value;
  }
  return raw;
}

function asText(raw: unknown): string {
  const v = fieldValue(raw);
  return v == null ? "" : String(v);
}

function asList(raw: unknown): string {
  const v = fieldValue(raw);
  if (Array.isArray(v)) {
    // Values are stored tagged ({value, provenance}); unwrap each one.
    return v.map((x) => String(fieldValue(x) ?? "")).filter(Boolean).join(", ");
  }
  return v == null ? "" : String(v);
}

/**
 * A list of plain strings. Some stored lists carry objects that are not the
 * `{value}` wrapper (`{label, …}`), and `String()` on those rendered
 * `[object Object]` on screen; only real strings are kept.
 */
function asItems(raw: unknown): string[] {
  const v = fieldValue(raw);
  if (!Array.isArray(v)) return [];
  return v
    .map((x) => fieldValue(x))
    .filter((x): x is string => typeof x === "string" && x.trim().length > 0);
}

function tagged<T>(value: T, provenance = "USER_SUPPLIED") {
  return { value, provenance };
}

function personaFrom(form: FormState): ChannelPersona {
  return {
    niche: tagged(form.niche.trim()),
    audience: tagged(form.audience.trim()),
    audience_level: tagged(form.audience_level),
    language: tagged(form.language.trim() || "en"),
    region: tagged(form.region.trim()),
    expertise: tagged(split(form.expertise)),
    interests: tagged(split(form.interests)),
    point_of_view: tagged(form.point_of_view.trim()),
    equipment: tagged(form.equipment.trim()),
    format: tagged(form.format),
    time_availability: tagged(form.time_availability.trim()),
    content_pillars: tagged(split(form.content_pillars)),
    exclusions: tagged(split(form.exclusions)),
    goals: tagged(split(form.goals)),
  };
}

function strategyFrom(form: FormState): ChannelStrategy {
  return {
    positioning: tagged(form.positioning.trim()),
    content_pillars: tagged(split(form.content_pillars)),
    cadence: tagged(form.cadence.trim()),
    differentiators: tagged(split(form.differentiators)),
    goals: tagged(split(form.goals)),
  };
}

function formFrom(channel: Channel): FormState {
  const p = channel.persona || {};
  const s = channel.strategy || {};
  return {
    ...EMPTY,
    display_name: channel.display_name || channel.channel_ref || "",
    platform: channel.platform || "youtube",
    channel_ref: channel.connection_method === "public_reference" ? channel.channel_ref : "",
    niche: asText(p.niche),
    audience: asText(p.audience),
    audience_level: asText(p.audience_level) || "mixed",
    language: asText(p.language) || "en",
    region: asText(p.region),
    expertise: asList(p.expertise),
    interests: asList(p.interests),
    point_of_view: asText(p.point_of_view),
    equipment: asText(p.equipment),
    format: asText(p.format) || "youtube_long",
    time_availability: asText(p.time_availability),
    content_pillars: asList(p.content_pillars) || asList(s.content_pillars),
    exclusions: asList(p.exclusions),
    goals: asList(p.goals) || asList(s.goals),
    positioning: asText(s.positioning),
    cadence: asText(s.cadence),
    differentiators: asList(s.differentiators),
  };
}

function PersonaSummary({ channel }: { channel: Channel }) {
  const p = channel.persona || {};
  const bits: string[] = [];
  const niche = asText(p.niche);
  const audience = asText(p.audience);
  const level = asText(p.audience_level);
  const expertise = asItems(p.expertise);
  const pillars = asItems(p.content_pillars);
  const pov = asText(p.point_of_view);
  if (niche) bits.push(niche);
  if (audience) bits.push(`${audience}${level ? ` · ${level}` : ""}`);
  if (expertise.length) bits.push(expertise.join(", "));
  if (pillars.length) bits.push(`pillars: ${pillars.join(", ")}`);
  if (pov) bits.push(`POV: ${pov}`);
  const strategy = channel.strategy || {};
  const positioning = asText(strategy.positioning);
  if (positioning) bits.push(`strategy: ${positioning}`);
  if (!bits.length) return <span className="text-xs text-muted">No persona or strategy saved yet.</span>;
  return (
    <span className="text-xs text-muted">
      {bits.slice(0, 4).join(" · ")}
      {bits.length > 4 ? ` · +${bits.length - 4} more` : ""}
    </span>
  );
}

export function ChannelsList() {
  const [channels, setChannels] = useState<ChannelFull[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  // Live pipeline numbers per channel, from the same dashboard read the desk uses.
  const [live, setLive] = useState<Record<string, DashboardChannel>>({});

  const load = useCallback(async () => {
    try {
      setChannels((await channelApi.list()).items);
      setError(null);
      dashboardApi
        .dashboard()
        .then((d) => setLive(Object.fromEntries(d.channels.map((c) => [c.id, c]))))
        .catch(() => {});
    } catch (e) {
      setError(errorText(e, "Could not load channels"));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const count = channels.length;
  const working = Object.values(live).reduce((n, c) => n + c.active_runs, 0);

  return (
    <div className="flex flex-col gap-12" data-tour="channels-page">
      <PageHead
        index="Your channels"
        title={
          count > 1 ? (
            <>
              <Mark>{count}</Mark> channels, one brain each
            </>
          ) : (
            "Channels"
          )
        }
        lede="Each channel keeps its own persona, strategy, topics and ideas. Nothing learned on one leaks into another."
        actions={
          <>
            <Go href="/channels/new?mode=existing">Add existing</Go>
            <Go href="/channels/new" variant="primary">
              Create channel
            </Go>
          </>
        }
      />
      <PageState
        loading={loading}
        error={error}
        empty={!loading && count === 0}
        emptyTitle="No channels yet"
        emptyBody="Plan a new channel or add one you already run. It takes about two minutes."
        emptyAction={
          <Go href="/channels/new" variant="primary" size="lg">
            Create channel
          </Go>
        }
      >
        <Block
          title="Where each one stands"
          aside={working > 0 ? <Status kind="running">{working} researching</Status> : null}
        >
          <Ledger label="Channels">
            {channels.map((channel) => {
              const name = channel.display_name || channel.handle || channel.channel_ref;
              // Two channels can share a display name; show the handle so they
              // are never indistinguishable.
              const handle = channel.handle ? `@${String(channel.handle).replace(/^@+/, "")}` : null;
              const connection = connectionOf(channel);
              const updated = ago(channel.metadata_refreshed_at);
              const now = live[channel.id];
              const facts = [
                channel.handle,
                channel.subscribers != null ? `${compact(channel.subscribers)} subscribers` : null,
                channel.video_count != null ? `${compact(channel.video_count)} videos` : null,
                channel.category,
              ].filter(Boolean);
              return (
                <LedgerRow
                  key={channel.id}
                  href={`/channels/${channel.id}`}
                  lead={<Avatar url={channel.avatar_url} name={name} />}
                  title={
                    <span className="app-h3">
                      {name}
                      {handle ? (
                        <span className="ml-2 align-middle font-mono text-[0.72rem] font-normal uppercase tracking-[0.14em] text-muted">
                          {handle}
                        </span>
                      ) : null}
                    </span>
                  }
                  detail={
                    <>
                      {facts.length ? `${facts.join(" · ")} · ` : ""}
                      <PersonaSummary channel={channel} />
                      {channel.provider_status === "failed" ? (
                        <span className="text-danger"> · Refresh failed</span>
                      ) : connection !== "planned" && updated ? (
                        ` · Updated ${updated}${channel.freshness === "stale" ? ", stale" : ""}`
                      ) : null}
                    </>
                  }
                  meta={
                    now ? (
                      <span className="flex items-center gap-4">
                        <span>
                          {now.ideas_total} idea{now.ideas_total === 1 ? "" : "s"}
                        </span>
                        {now.new_ideas > 0 ? <span className="text-text">{now.new_ideas} new</span> : null}
                      </span>
                    ) : null
                  }
                  actions={
                    <>
                      {now && now.active_runs > 0 ? (
                        <Status kind="running">Researching</Status>
                      ) : (
                        <Status kind={connection === "oauth" ? "done" : connection === "planned" ? "planned" : "queued"}>
                          {CONNECTION_LABEL[connection]}
                        </Status>
                      )}
                      <Go href={`/ideas?channel=${channel.id}`}>Ideas</Go>
                      <Go href={`/channels/${channel.id}`} variant="secondary">
                        Open
                      </Go>
                    </>
                  }
                />
              );
            })}
          </Ledger>
        </Block>
      </PageState>
    </div>
  );
}

/** Versioned persona + strategy editor for an existing channel
 *  (`PUT /me/channels/{id}` keeps every previous version). */
export function ChannelPersonaEditor({
  channelId,
  embedded = false,
  onSaved,
}: {
  channelId: string;
  embedded?: boolean;
  onSaved?: () => void;
}) {
  const router = useRouter();
  const editingId = channelId;
  const [form, setForm] = useState<FormState>({ ...EMPTY });
  const [base, setBase] = useState<{ persona: ChannelPersona; strategy: ChannelStrategy }>({ persona: {}, strategy: {} });
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const toast = useToast();

  useEffect(() => {
    api
      .channels()
      .then((res) => {
        const channel = res.items.find((c) => c.id === editingId);
        if (channel) {
          setForm(formFrom(channel));
          setBase({ persona: channel.persona || {}, strategy: channel.strategy || {} });
        } else setNotice("Channel not found.");
      })
      .catch((e) => setNotice(e instanceof Error ? e.message : "Could not load the channel"))
      .finally(() => setLoading(false));
  }, [editingId]);

  async function save(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setNotice(null);
    try {
      await api.updateChannel(editingId, {
        persona: { ...base.persona, ...personaFrom(form) },
        strategy: { ...base.strategy, ...strategyFrom(form) },
      });
      toast("Persona and strategy saved as new versions", "success");
      if (embedded) onSaved?.();
      else router.push(`/channels/${editingId}`);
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
      {embedded ? null : (
        <WorkHeader
          eyebrow="Channels"
          title="Persona and strategy"
          actions={
            <Link href={`/channels/${editingId}`} className="text-sm text-muted hover:text-text">
              Back to channel
            </Link>
          }
        />
      )}
      <PageState loading={loading} error={null} empty={false}>
        <form onSubmit={save} className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
          <div className="flex flex-col gap-6">
            {notice ? <Notice tone="warn">{notice}</Notice> : null}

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
              <p className="text-xs text-muted">Every save keeps the previous version. Research reads the latest.</p>
              <div className="flex flex-wrap gap-2">
                <Button type="submit" disabled={busy}>
                  {busy ? "Saving…" : "Save new versions"}
                </Button>
                {embedded ? null : (
                  <Link href={`/channels/${editingId}`}>
                    <Button type="button" variant="outline">Cancel</Button>
                  </Link>
                )}
              </div>
            </Card>
          </div>
        </form>
      </PageState>
    </div>
  );
}

const REFERENCE_KINDS = [
  { value: "CREATOR_ADDED_REFERENCE", label: "Creator added" },
  { value: "PUBLIC_REFERENCE", label: "Public reference" },
  { value: "SYSTEM_SUGGESTED_REFERENCE", label: "System suggested" },
];

function kindTone(kind: string): "success" | "muted" | "accent" {
  if (kind === "PUBLIC_REFERENCE") return "success";
  if (kind === "VERIFIED_CONNECTED") return "accent";
  return "muted";
}

export function ReferenceChannels({ channelId }: { channelId: string }) {
  const [items, setItems] = useState<ReferenceChannel[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [ref, setRef] = useState("");
  const [name, setName] = useState("");
  const [why, setWhy] = useState("");
  const [kind, setKind] = useState("CREATOR_ADDED_REFERENCE");
  const [editing, setEditing] = useState<ReferenceChannel | null>(null);
  const toast = useToast();

  const load = useCallback(async () => {
    try {
      setItems((await api.references(channelId, true)).items);
      setNotice(null);
    } catch (e) {
      setNotice(e instanceof Error ? e.message : "Could not load references");
    } finally {
      setLoading(false);
    }
  }, [channelId]);

  useEffect(() => {
    void load();
  }, [load]);

  async function add(event: React.FormEvent) {
    event.preventDefault();
    if (!ref.trim() && !name.trim()) {
      setNotice("Add a channel link, handle or name.");
      return;
    }
    setBusy(true);
    setNotice(null);
    try {
      await api.addReference(channelId, {
        ref: ref.trim() || undefined,
        display_name: name.trim() || undefined,
        kind,
        why_relevant: why.trim() || undefined,
      });
      // Reload with include_archived: the add response is the non-archived
      // list, and replacing state with it would hide archived cards.
      await load();
      setRef("");
      setName("");
      setWhy("");
      toast("Reference added", "success");
    } catch (e) {
      setNotice(e instanceof Error ? e.message : "Could not add the reference");
    } finally {
      setBusy(false);
    }
  }

  async function saveEdit(event: React.FormEvent) {
    event.preventDefault();
    if (!editing) return;
    setBusy(true);
    setNotice(null);
    try {
      await api.updateReference(channelId, editing.id, {
        why_relevant: editing.why_relevant,
        notes: editing.notes,
        observations: editing.observations,
        content_pillars: editing.content_pillars,
        video_formats: editing.video_formats,
        attribution: editing.attribution,
      });
      setEditing(null);
      await load();
      toast("Reference updated", "success");
    } catch (e) {
      setNotice(e instanceof Error ? e.message : "Could not update the reference");
    } finally {
      setBusy(false);
    }
  }

  async function archive(item: ReferenceChannel) {
    setBusy(true);
    setNotice(null);
    try {
      await api.updateReference(channelId, item.id, { archived: !item.archived });
      await load();
    } catch (e) {
      setNotice(e instanceof Error ? e.message : "Could not update the reference");
    } finally {
      setBusy(false);
    }
  }

  async function remove(item: ReferenceChannel) {
    if (!window.confirm(
      "Remove this reference? Its notes and observations will be lost.",
    )) return;
    setBusy(true);
    setNotice(null);
    try {
      await api.deleteReference(channelId, item.id);
      await load();
    } catch (e) {
      setNotice(e instanceof Error ? e.message : "Could not remove the reference");
    } finally {
      setBusy(false);
    }
  }

  async function addVideo(item: ReferenceChannel) {
    const url = window.prompt("Paste a video URL to save as a reference");
    if (!url) return;
    setBusy(true);
    try {
      await api.addReferenceVideo(channelId, item.id, { source_url: url });
      await load();
    } catch (e) {
      setNotice(e instanceof Error ? e.message : "Could not save the video");
    } finally {
      setBusy(false);
    }
  }

  async function removeVideo(item: ReferenceChannel, videoId: string) {
    setBusy(true);
    try {
      await api.deleteReferenceVideo(channelId, item.id, videoId);
      await load();
    } catch (e) {
      setNotice(e instanceof Error ? e.message : "Could not remove the video");
    } finally {
      setBusy(false);
    }
  }

  const list = items;

  return (
    <Section title="Reference channels" count={list.length}>
      <div className="flex flex-col gap-4">
        <Card className="flex flex-col gap-3">
          <form onSubmit={add} className="grid gap-3 sm:grid-cols-[minmax(0,1fr)_minmax(0,1fr)_auto]">
            <Field label="Channel link or handle" hint="@handle, youtube.com/channel/UC… or a URL.">
              <Input value={ref} onChange={(e) => setRef(e.target.value)} placeholder="@handle" />
            </Field>
            <Field label="Name">
              <Input value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. Pindi Kitchen" />
            </Field>
            <Field label="Kind">
              <Select value={kind} onChange={(e) => setKind(e.target.value)}>
                {REFERENCE_KINDS.map((k) => <option key={k.value} value={k.value}>{k.label}</option>)}
              </Select>
            </Field>
            <Field label="Why it matters" hint="What this reference contributes to the strategy.">
              <Input value={why} onChange={(e) => setWhy(e.target.value)} placeholder="Format and packaging reference" />
            </Field>
            <div className="sm:col-span-3">
              <Button type="submit" disabled={busy || (!ref.trim() && !name.trim())}>Add reference</Button>
            </div>
          </form>
          {notice ? <Notice tone="warn">{notice}</Notice> : null}
          <p className="text-xs text-muted">
            A reference never claims ownership. Public references resolve through
            the YouTube Data API and store only what is publicly visible; no
            analytics are invented.
          </p>
        </Card>

        {loading ? (
          <Card><p className="text-sm text-muted">Loading references…</p></Card>
        ) : list.length === 0 ? (
          <Card>
            <EmptyState
              title="No references yet"
              body="Add a competitor, a peer or a format reference to inform this channel's strategy."
            />
          </Card>
        ) : (
          <div className="grid gap-3 md:grid-cols-2">
            {list.map((item) =>
              editing?.id === item.id ? (
                <Card key={item.id} className="flex flex-col gap-3">
                  <form onSubmit={saveEdit} className="flex flex-col gap-3">
                    <Field label="Why it matters">
                      <Textarea
                        value={editing.why_relevant || ""}
                        onChange={(e) => setEditing({ ...editing, why_relevant: e.target.value })}
                      />
                    </Field>
                    <Field label="Content pillars (comma separated)">
                      <Input
                        value={(editing.content_pillars || []).join(", ")}
                        onChange={(e) => setEditing({ ...editing, content_pillars: split(e.target.value) })}
                      />
                    </Field>
                    <Field label="Video formats (comma separated)">
                      <Input
                        value={(editing.video_formats || []).join(", ")}
                        onChange={(e) => setEditing({ ...editing, video_formats: split(e.target.value) })}
                      />
                    </Field>
                    <Field label="Creator observations">
                      <Textarea
                        value={editing.observations || ""}
                        onChange={(e) => setEditing({ ...editing, observations: e.target.value })}
                        placeholder="What this channel does well, and what it does not"
                      />
                    </Field>
                    <Field label="Source attribution">
                      <Input
                        value={editing.attribution || ""}
                        onChange={(e) => setEditing({ ...editing, attribution: e.target.value })}
                        placeholder="e.g. YouTube channel URL"
                      />
                    </Field>
                    <div className="flex gap-2">
                      <Button type="submit" disabled={busy}>Save</Button>
                      <Button type="button" variant="outline" onClick={() => setEditing(null)}>Cancel</Button>
                    </div>
                  </form>
                </Card>
              ) : (
                <Card key={item.id} className="flex flex-col gap-2">
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <h3 className="text-sm font-semibold leading-snug">
                        {item.display_name || item.ref || "Reference"}
                      </h3>
                      <p className="font-mono text-[10px] text-muted">
                        {item.kind}
                        {item.subscriber_count != null ? ` · ${item.subscriber_count} subscribers` : ""}
                        {item.freshness_at ? ` · checked ${item.freshness_at.slice(0, 10)}` : ""}
                      </p>
                    </div>
                    <Badge tone={kindTone(item.kind)}>{item.archived ? "archived" : "active"}</Badge>
                  </div>
                  {item.source_url ? (
                    <a href={item.source_url} target="_blank" rel="noreferrer" className="text-xs text-accent hover:underline">
                      {item.source_url}
                    </a>
                  ) : null}
                  {item.why_relevant ? <p className="text-xs text-muted">{item.why_relevant}</p> : null}
                  {asItems(item.content_pillars).length ? (
                    <p className="text-xs text-muted">pillars: {asItems(item.content_pillars).join(", ")}</p>
                  ) : null}
                  {item.video_formats?.length ? (
                    <p className="text-xs text-muted">formats: {item.video_formats.join(", ")}</p>
                  ) : null}
                  {item.observations ? <p className="text-xs text-muted">{item.observations}</p> : null}
                  {item.videos?.length ? (
                    <ul className="flex flex-col gap-1">
                      {item.videos.map((v) => (
                        <li key={v.id} className="flex items-center gap-2 text-xs">
                          <a href={v.source_url} target="_blank" rel="noreferrer" className="truncate text-accent hover:underline">
                            {v.title || v.source_url}
                          </a>
                          <button type="button" className="text-muted hover:text-text" onClick={() => removeVideo(item, v.id)}>
                            remove
                          </button>
                        </li>
                      ))}
                    </ul>
                  ) : null}
                  <div className="mt-auto flex flex-wrap gap-3 border-t border-border pt-2">
                    <button type="button" className="text-sm text-accent hover:underline" onClick={() => setEditing(item)}>
                      Edit
                    </button>
                    <button type="button" className="text-sm text-muted hover:text-text" onClick={() => addVideo(item)}>
                      Save a video
                    </button>
                    <button type="button" className="text-sm text-muted hover:text-text" onClick={() => archive(item)}>
                      {item.archived ? "Unarchive" : "Archive"}
                    </button>
                    <button type="button" className="text-sm text-muted hover:text-text" onClick={() => remove(item)}>
                      Remove
                    </button>
                  </div>
                </Card>
              )
            )}
          </div>
        )}
      </div>
    </Section>
  );
}
