"use client";

import { useCallback, useEffect, useMemo, useState, type FormEvent, type ReactNode } from "react";
import Link from "next/link";
import {
  api,
  type CreativeMemoryItem,
  type DiscoveredVideo,
  type Discovery,
  type DiscoveryChannel,
  type ReferenceChannel,
  type ResearchBrief,
  type StoredCandidate,
} from "@/lib/api";
import { Badge, Button, Dialog, Input, PageState, Select, useToast } from "@/components/ui";
import { channelApi } from "@/lib/channel-api";
import { Metric, WorkEmpty, WorkHeader } from "./work";
import { Icon } from "./icons";

/* ------------------------------------------------------------------ helpers */

const COMPACT = new Intl.NumberFormat("en", { notation: "compact", maximumFractionDigits: 1 });

function views(n: number | null): string {
  return n == null ? "—" : COMPACT.format(n);
}

function duration(seconds: number | null): string {
  if (seconds == null || seconds <= 0) return "—";
  const total = Math.round(seconds);
  const m = Math.floor(total / 60);
  const s = total % 60;
  return m >= 60 ? `${Math.floor(m / 60)}h ${m % 60}m` : `${m}:${String(s).padStart(2, "0")}`;
}

function age(iso: string | null | undefined): string {
  if (!iso) return "—";
  const then = new Date(iso);
  if (Number.isNaN(then.getTime())) return "—";
  const days = Math.floor((Date.now() - then.getTime()) / 86_400_000);
  if (days <= 0) return "today";
  if (days === 1) return "yesterday";
  if (days < 31) return `${days}d ago`;
  const months = Math.floor(days / 30);
  return months < 12 ? `${months}mo ago` : `${Math.floor(months / 12)}y ago`;
}

function formatLabel(format: string): string {
  return format === "unknown" ? "format unknown" : format === "shorts" ? "Short" : "Long";
}

const shortTitle = (s: string, n = 60) => (s.length > n ? `${s.slice(0, n - 1).trimEnd()}…` : s);

type SortKey = "recent" | "views" | "shortest" | "longest" | "relevant";

const SORTS: { id: SortKey; label: string }[] = [
  { id: "recent", label: "Newest first" },
  { id: "relevant", label: "Most terms matched" },
  { id: "views", label: "Most viewed" },
  { id: "shortest", label: "Shortest" },
  { id: "longest", label: "Longest" },
];

/* --------------------------------------------------------------- video card */

function VideoCard({
  video,
  selected,
  onCompare,
  onSave,
  onRemember,
}: {
  video: DiscoveredVideo;
  selected: boolean;
  onCompare: (video: DiscoveredVideo) => void;
  onSave: (video: DiscoveredVideo) => void;
  onRemember: (video: DiscoveredVideo) => void;
}) {
  return (
    <article className="group flex flex-col gap-3 rounded-md bg-surface p-3 ring-surface transition duration-300 ease-out hover:bg-surface-2">
      <Link
        href={`/discover/${video.video_id}`}
        className="relative block aspect-video overflow-hidden rounded-sm bg-surface-2"
      >
        {video.thumbnail ? (
          // eslint-disable-next-line @next/next/no-img-element
          <img
            src={video.thumbnail}
            alt=""
            loading="lazy"
            className="h-full w-full object-cover transition duration-500 ease-out group-hover:scale-[1.02]"
          />
        ) : (
          <div className="flex h-full items-center justify-center text-muted">
            <Icon name="film" className="h-6 w-6" />
          </div>
        )}
        <span className="absolute bottom-2 right-2 rounded-sm bg-ink/80 px-1.5 py-0.5 font-mono text-[10px] text-paper">
          {duration(video.duration_seconds)}
        </span>
        <span className="absolute left-2 top-2">
          <Badge tone={video.format === "shorts" ? "accent" : "muted"}>
            {formatLabel(video.format)}
          </Badge>
        </span>
      </Link>

      <div className="flex flex-col gap-2">
        <h3 className="line-clamp-2 text-sm font-medium leading-snug">
          <Link
            href={`/discover/${video.video_id}`}
            className="transition duration-200 ease-out hover:text-accent"
          >
            {video.title}
          </Link>
        </h3>
        <p className="truncate text-xs text-muted">
          {video.channel_title || "Unknown channel"} · {age(video.published_at)}
        </p>
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1 font-mono text-[11px] text-muted">
          <span>{views(video.view_count)} views</span>
          <span>{views(video.like_count)} likes</span>
          <span>{views(video.comment_count)} comments</span>
        </div>
        {video.matched_terms?.length > 0 && (
          <p className="truncate text-[11px] text-muted">
            matches: <span className="text-text">{video.matched_terms?.join(", ")}</span>
          </p>
        )}
        <div className="flex flex-wrap gap-1">
          {video.families.slice(0, 3).map((family) => (
            <span
              key={family}
              className="rounded-sm bg-surface-2 px-1.5 py-0.5 font-mono text-[10px] uppercase tracking-[0.12em] text-muted"
            >
              {family}
            </span>
          ))}
          {video.strategy && (
            <span className="rounded-sm bg-surface-2 px-1.5 py-0.5 font-mono text-[10px] uppercase tracking-[0.12em] text-muted">
              {video.strategy}
            </span>
          )}
        </div>
        <p className="text-[11px] text-muted">
          retrieved {age(video.retrieved_at)} · topic {video.topic_name}
        </p>
      </div>

      <div className="mt-auto flex flex-wrap items-center gap-2 pt-1">
        <Button size="sm" variant="outline" onClick={() => onSave(video)}>
          <Icon name="plus" className="h-3.5 w-3.5" /> Save
        </Button>
        <Button
          size="sm"
          variant="ghost"
          aria-pressed={selected}
          onClick={() => onCompare(video)}
        >
          <Icon name="check" className="h-3.5 w-3.5" /> Compare
        </Button>
        <Button size="sm" variant="ghost" onClick={() => onRemember(video)}>
          <Icon name="spark" className="h-3.5 w-3.5" /> More like this
        </Button>
        <a
          href={video.url}
          target="_blank"
          rel="noreferrer"
          className="ml-auto inline-flex items-center gap-1 text-xs text-muted transition duration-200 ease-out hover:text-text"
        >
          <Icon name="play" className="h-3.5 w-3.5" /> Source
        </a>
      </div>
    </article>
  );
}

/* ------------------------------------------------------------------- briefs */

function BriefPanel({ brief }: { brief: ResearchBrief }) {
  const b = brief.brief || {};
  const landscape = b.video_landscape || {};
  const [open, setOpen] = useState(false);
  return (
    <section className="flex flex-col gap-3 rounded-md bg-surface p-4 ring-surface">
      <header className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-col gap-1">
          <span className="folio">Research brief</span>
          <h3 className="text-base font-medium">{brief.topic_name}</h3>
        </div>
        <Button size="sm" variant="ghost" onClick={() => setOpen((v) => !v)} aria-expanded={open}>
          {open ? "Hide" : "Show"}
        </Button>
      </header>
      <p className="text-xs text-muted">
        {landscape.videos ?? 0} references · {landscape.channels ?? 0} channels ·
        {" "}updated {age(brief.updated_at)}
      </p>
      {open && (
        <div className="flex flex-col gap-4 text-sm">
          <div className="grid gap-3 sm:grid-cols-3">
            <Metric label="Long" value={landscape.formats?.long ?? 0} />
            <Metric label="Shorts" value={landscape.formats?.shorts ?? 0} />
            <Metric label="Unknown" value={landscape.formats?.unknown ?? 0} />
          </div>
          <section>
            <h4 className="folio mb-2">Repeated premises</h4>
            {b.repeated_premises?.length ? (
              <ul className="flex flex-col gap-1.5 text-sm">
                {b.repeated_premises.map((c) => (
                  <li key={c.term} className="text-muted">
                    <span className="text-text">{c.count}</span> references share
                    “{c.term}” — {c.titles.slice(0, 2).join("; ")}
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-sm text-muted">No repeated wording observed.</p>
            )}
          </section>
          <section>
            <h4 className="folio mb-2">Underexplored questions</h4>
            {b.underexplored_questions?.length ? (
              <ul className="flex flex-wrap gap-1.5">
                {b.underexplored_questions.map((q) => (
                  <li key={q}>
                    <Badge tone="needs">{q}</Badge>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-sm text-muted">Every planned angle returned something.</p>
            )}
          </section>
          <section>
            <h4 className="folio mb-2">Audience problems</h4>
            {b.audience_problems?.length ? (
              <ul className="flex flex-col gap-1.5 text-sm">
                {b.audience_problems.map((p, i) => (
                  <li key={i} className="text-muted">{p.problem}</li>
                ))}
              </ul>
            ) : (
              <p className="text-sm text-muted">No audience-problem evidence retrieved.</p>
            )}
          </section>
          <section>
            <h4 className="folio mb-2">Evidence limitations</h4>
            <ul className="flex flex-col gap-1.5 text-sm text-muted">
              {(b.evidence_limitations || []).map((line, i) => (
                <li key={i}>{line}</li>
              ))}
            </ul>
          </section>
          <p className="text-xs text-muted">
            Observations come from public metadata only. No video was watched,
            transcribed or analysed.
          </p>
        </div>
      )}
    </section>
  );
}

/* -------------------------------------------------------------- main view */

export function Discover({ channelId }: { channelId: string }) {
  const toast = useToast();
  const [data, setData] = useState<Discovery | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [q, setQ] = useState("");
  const [format, setFormat] = useState("all");
  const [family, setFamily] = useState("all");
  const [topic, setTopic] = useState("all");
  const [sort, setSort] = useState<SortKey>("recent");
  const [compare, setCompare] = useState<DiscoveredVideo[]>([]);
  const [saving, setSaving] = useState<DiscoveredVideo | null>(null);
  const [references, setReferences] = useState<ReferenceChannel[]>([]);
  const [addingReference, setAddingReference] = useState(false);
  const [memory, setMemory] = useState<CreativeMemoryItem[]>([]);
  const [candidates, setCandidates] = useState<StoredCandidate[]>([]);
  const [collections, setCollections] = useState<ReferenceChannel[]>([]);
  const [generating, setGenerating] = useState(false);

  const load = useCallback(async () => {
    if (!channelId) return;
    setLoading(true);
    try {
      const res = await api.channelDiscovery(channelId, "?limit=200");
      setData(res);
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not load discovery");
    } finally {
      setLoading(false);
    }
  }, [channelId]);

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => {
    if (!channelId) return;
    api.creativeMemory(channelId).then((res) => setMemory(res.items)).catch(() => {});
    api.storedCandidates(channelId)
      .then((res) => setCandidates(res.items))
      .catch(() => {});
    api.references(channelId, true)
      .then((res) => setCollections(res.items.filter((r) => !r.archived)))
      .catch(() => {});
  }, [channelId]);

  const families = useMemo(() => {
    const set = new Set<string>();
    for (const v of data?.videos || []) for (const f of v.families) set.add(f);
    return [...set].sort();
  }, [data]);

  const topics = useMemo(() => {
    const map = new Map<string, string>();
    for (const v of data?.videos || []) map.set(v.topic_id, v.topic_name);
    return [...map.entries()].map(([id, name]) => ({ id, name }));
  }, [data]);

  const visible = useMemo(() => {
    const term = q.trim().toLowerCase();
    // Defensive: the API already picks one topic per video, but a reference must
    // never render twice even if a future query changes.
    const seen = new Set<string>();
    const rows = (data?.videos || []).filter((v) => {
      if (seen.has(v.video_id)) return false;
      seen.add(v.video_id);
      return true;
    }).filter((v) => {
      if (format !== "all" && v.format !== format) return false;
      if (family !== "all" && !v.families.includes(family)) return false;
      if (topic !== "all" && v.topic_id !== topic) return false;
      if (!term) return true;
      return `${v.title} ${v.summary || ""} ${v.channel_title || ""}`
        .toLowerCase().includes(term);
    });
    const by: Record<SortKey, (a: DiscoveredVideo, b: DiscoveredVideo) => number> = {
      recent: (a, b) => String(b.published_at || "").localeCompare(String(a.published_at || "")),
      relevant: (a, b) => (b.matched_terms?.length ?? 0) - (a.matched_terms?.length ?? 0),
      views: (a, b) => (b.view_count || 0) - (a.view_count || 0),
      shortest: (a, b) => (a.duration_seconds || Infinity) - (b.duration_seconds || Infinity),
      longest: (a, b) => (b.duration_seconds || -1) - (a.duration_seconds || -1),
    };
    return [...rows].sort(by[sort]);
  }, [data, q, format, family, topic, sort]);

  const quota = data?.quota;

  /** Coverage gaps and audience questions that the briefs actually evidence. */
  const gaps = useMemo(() => {
    const questions: string[] = [];
    const problems: string[] = [];
    for (const b of data?.briefs ?? []) {
      for (const q of b.brief?.underexplored_questions ?? []) {
        if (q && !questions.includes(q)) questions.push(q);
      }
      for (const p of b.brief?.audience_problems ?? []) {
        if (p?.problem && !problems.includes(p.problem)) problems.push(p.problem);
      }
    }
    return { questions: questions.slice(0, 8), problems: problems.slice(0, 8) };
  }, [data]);

  function toggleCompare(video: DiscoveredVideo) {
    setCompare((rows) => {
      const seen = rows.some((r) => r.video_id === video.video_id);
      if (seen) return rows.filter((r) => r.video_id !== video.video_id);
      if (rows.length >= 4) {
        toast("Compare holds at most four references", "danger");
        return rows;
      }
      return [...rows, video];
    });
  }

  async function openSave(video: DiscoveredVideo) {
    setSaving(video);
    try {
      const res = await api.references(channelId, true);
      setReferences(res.items.filter((r) => !r.archived));
    } catch (e) {
      toast(e instanceof Error ? e.message : "Could not load reference channels", "danger");
    }
  }

  async function saveTo(referenceId: string) {
    if (!saving) return;
    try {
      await api.addReferenceVideo(channelId, referenceId, {
        source_url: saving.url,
        title: saving.title,
      });
      toast("Saved to the reference channel", "success");
      setSaving(null);
    } catch (e) {
      toast(e instanceof Error ? e.message : "Could not save the reference", "danger");
    }
  }

  function remember(video: DiscoveredVideo) {
    // A real signal in the creator-memory store: the lab reads it as steer, so
    // "more like this" is not a decorative star.
    toast("Recording what you like…", "info");
    api.rememberSignal({
      signal: "more_like_this",
      channel_id: channelId,
      topic_id: video.topic_id,
      note: video.title,
    })
      .then(() => {
        toast("Saved to channel memory", "success");
        return api.creativeMemory(channelId);
      })
      .then((res) => setMemory(res.items))
      .catch((e) => toast(
        e instanceof Error ? e.message : "Could not record the signal", "danger"));
  }

  /**
   * Opportunity generation from the selection: the chosen references become one
   * real topic ("what these N references cover, and what they do not") and a real
   * standard run starts on it. No fabricated findings — the run does the work.
   */
  async function generateFromSelection() {
    if (compare.length < 2 || generating) return;
    setGenerating(true);
    try {
      const listed = compare
        .map((v) => `“${v.title}” (${v.channel_title || "unknown channel"})`)
        .join("; ");
      const text = `Go beyond these ${compare.length} references: ${listed}. What do they all leave unanswered?`;
      await channelApi.addInterests(channelId, [{ label: shortTitle(text), question: text }]);
      const after = await channelApi.interests(channelId);
      const found = (after.items ?? []).find((i) => i.question === text);
      if (!found) throw new Error("The selection was saved, but its topic could not be researched.");
      const res = await channelApi.researchBatch(channelId, { interest_ids: [found.id], mode: "daily" });
      const started = res.runs.filter((r) => r.run_id && !r.duplicate).length;
      toast(
        res.waiting_for_worker
          ? "Selection queued. It starts when your computer is online — follow it in Research."
          : started
            ? `Research started on this selection in ${started} topic${started === 1 ? "" : "s"}. Follow it in Research.`
            : "Those references are already being researched.",
        started ? "success" : undefined,
      );
      setCompare([]);
    } catch (e) {
      toast(e instanceof Error ? e.message : "Could not turn the selection into research", "danger");
    } finally {
      setGenerating(false);
    }
  }

  async function addReferenceChannel(event: FormEvent<HTMLFormElement>) {    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const ref = String(form.get("ref") || "").trim();
    const name = String(form.get("name") || "").trim();
    if (!ref && !name) {
      toast("Add a channel link, handle or name.", "danger");
      return;
    }
    try {
      await api.addReference(channelId, {
        ref: ref || undefined,
        display_name: name || undefined,
        kind: "CREATOR_ADDED_REFERENCE",
        why_relevant: "Added from the Discover workspace",
      });
      toast("Reference channel added", "success");
      setAddingReference(false);
    } catch (e) {
      toast(e instanceof Error ? e.message : "Could not add the reference channel", "danger");
    }
  }

  if (!channelId) {
    return (
      <WorkEmpty
        title="Add a channel to start discovering"
        body="Discovery reads the topics and reference channels of one channel. Add yours first."
        action={
          <Link href="/channels">
            <Button>Go to Channels</Button>
          </Link>
        }
      />
    );
  }

  return (
    <div className="flex flex-col gap-6">
      <WorkHeader
        eyebrow="Discover"
        title="What already exists"
        status="idle"
        actions={
          <>
            <Metric label="References" value={data?.count ?? 0} />
            <Metric label="Channels" value={data?.channels?.length ?? 0} />
            <Metric
              label="Searches left"
              value={quota?.allowed_queries ?? "—"}
              hint={quota ? `${quota.remaining_units.toLocaleString()} units after reserve` : undefined}
            />
          </>
        }
      />

      {error && (
        <p className="rounded-md bg-danger-soft px-4 py-3 text-sm text-danger" role="alert">
          {error}
        </p>
      )}

      <div className="flex flex-wrap items-center gap-2">
        <Input
          type="search"
          value={q}
          onChange={(e) => setQ(e.target.value)}
          placeholder="Filter by title, description or channel"
          aria-label="Filter references"
          className="sm:max-w-sm"
        />
        <Select
          value={format}
          onChange={(e) => setFormat(e.target.value)}
          aria-label="Filter by format"
          className="sm:w-40"
        >
          <option value="all">All formats</option>
          <option value="long">Long</option>
          <option value="shorts">Shorts</option>
          <option value="unknown">Unknown</option>
        </Select>
        <Select
          value={family}
          onChange={(e) => setFamily(e.target.value)}
          aria-label="Filter by query family"
          className="sm:w-44"
        >
          <option value="all">All angles</option>
          {families.map((f) => (
            <option key={f} value={f}>{f}</option>
          ))}
        </Select>
        <Select
          value={topic}
          onChange={(e) => setTopic(e.target.value)}
          aria-label="Filter by topic"
          className="sm:w-48"
        >
          <option value="all">All topics</option>
          {topics.map((t) => (
            <option key={t.id} value={t.id}>{t.name}</option>
          ))}
        </Select>
        <Select
          value={sort}
          onChange={(e) => setSort(e.target.value as SortKey)}
          aria-label="Sort references"
          className="sm:w-44"
        >
          {SORTS.map((s) => (
            <option key={s.id} value={s.id}>{s.label}</option>
          ))}
        </Select>
        <Button
          variant="outline"
          size="md"
          className="ml-auto"
          onClick={() => setAddingReference(true)}
        >
          <Icon name="plus" className="h-4 w-4" /> Add reference channel
        </Button>
      </div>

      <PageState
        loading={loading && !data}
        error={null}
        empty={!!data && visible.length === 0}
        emptyTitle={q || format !== "all" || family !== "all" || topic !== "all"
          ? "No references match these filters"
          : "No video references yet"}
        emptyBody={q || format !== "all" || family !== "all" || topic !== "all"
          ? "Loosen the filters to see the references this channel has already found."
          : "Run research on a topic and the real videos it found will appear here."}
      >
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
          {visible.map((video) => (
            <VideoCard
              key={video.video_id}
              video={video}
              selected={compare.some((c) => c.video_id === video.video_id)}
              onCompare={toggleCompare}
              onSave={openSave}
              onRemember={remember}
            />
          ))}
        </div>
      </PageState>

      {compare.length > 0 && (
        <section className="flex flex-col gap-3 rounded-md bg-surface p-4 ring-surface">
          <header className="flex items-center justify-between gap-3">
            <h3 className="text-base font-medium">
              Compare {compare.length} approach{compare.length === 1 ? "" : "es"}
            </h3>
            <Button size="sm" variant="ghost" onClick={() => setCompare([])}>
              <Icon name="close" className="h-3.5 w-3.5" /> Clear
            </Button>
          </header>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            {compare.map((v) => (
              <div key={v.video_id} className="flex flex-col gap-2 rounded-sm bg-surface-2 p-3">
                <p className="line-clamp-2 text-sm font-medium">{v.title}</p>
                <p className="text-xs text-muted">{v.channel_title}</p>
                <dl className="grid grid-cols-2 gap-x-2 gap-y-1 font-mono text-[11px] text-muted">
                  <dt>views</dt><dd className="text-right">{views(v.view_count)}</dd>
                  <dt>likes</dt><dd className="text-right">{views(v.like_count)}</dd>
                  <dt>duration</dt><dd className="text-right">{duration(v.duration_seconds)}</dd>
                  <dt>format</dt><dd className="text-right">{formatLabel(v.format)}</dd>
                  <dt>angle</dt>
                  <dd className="text-right">{v.families.join(", ") || "—"}</dd>
                </dl>
                <a
                  href={v.url}
                  target="_blank"
                  rel="noreferrer"
                  className="mt-auto text-xs text-muted underline decoration-border underline-offset-4 hover:text-text"
                >
                  Open source
                </a>
              </div>
            ))}
          </div>
          <p className="text-xs text-muted">
            Public metadata only. Comparing titles, channels and formats is not a
            judgement of the videos.
          </p>
          <div className="flex flex-wrap items-center gap-2 border-t border-border pt-3">
            <Button size="sm" onClick={() => void generateFromSelection()} disabled={generating || compare.length < 2}>
              <Icon name="spark" className="h-3.5 w-3.5" />
              {generating ? "Starting…" : compare.length < 2 ? "Pick two to generate an angle" : "Turn this selection into research"}
            </Button>
            <span className="text-xs text-muted">
              Saves one topic naming these references and starts a standard run on it.
            </span>
          </div>
        </section>
      )}

      {(gaps.questions.length > 0 || gaps.problems.length > 0) && (
        <section className="flex flex-col gap-4 rounded-md bg-surface p-4 ring-surface">
          <header className="flex items-center justify-between gap-3">
            <div className="flex flex-col gap-1">
              <span className="folio">Coverage gaps</span>
              <h3 className="text-base font-medium">What the references do not answer</h3>
            </div>
            <Link href={`/research?channel_id=${channelId}`} className="text-xs text-muted underline decoration-border underline-offset-4 hover:text-text">
              Take these to Research
            </Link>
          </header>
          <div className="grid gap-4 sm:grid-cols-2">
            <div className="flex flex-col gap-2">
              <h4 className="folio">Underexplored questions</h4>
              {gaps.questions.length ? (
                <ul className="flex flex-col gap-1.5">
                  {gaps.questions.map((q) => (
                    <li key={q} className="flex items-start gap-2 text-sm text-muted">
                      <span aria-hidden className="mt-2 h-1.5 w-1.5 shrink-0 rounded-full bg-needs" />
                      {q}
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="text-sm text-muted">Every planned angle returned something.</p>
              )}
            </div>
            <div className="flex flex-col gap-2">
              <h4 className="folio">Audience problems with evidence</h4>
              {gaps.problems.length ? (
                <ul className="flex flex-col gap-1.5">
                  {gaps.problems.map((p) => (
                    <li key={p} className="flex items-start gap-2 text-sm text-muted">
                      <span aria-hidden className="mt-2 h-1.5 w-1.5 shrink-0 rounded-full bg-lavender" />
                      {p}
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="text-sm text-muted">No audience-problem evidence retrieved.</p>
              )}
            </div>
          </div>
          <p className="text-xs text-muted">
            From public metadata only. A question is listed because the briefs recorded it as
            unanswered — not because it was guessed.
          </p>
        </section>
      )}

      {collections.length > 0 && (
        <section className="flex flex-col gap-3 rounded-md bg-surface p-4 ring-surface">
          <header className="flex items-center justify-between gap-3">
            <div className="flex flex-col gap-1">
              <span className="folio">Saved collections</span>
              <h3 className="text-base font-medium">Reference channels you saved into</h3>
            </div>
            <span className="font-mono text-xs text-muted">{collections.length}</span>
          </header>
          <ul className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
            {collections.slice(0, 6).map((c) => (
              <li key={c.id} className="flex flex-col gap-1 rounded-sm bg-surface-2 p-3">
                <span className="truncate text-sm font-medium">
                  {c.display_name || c.resolved_handle || c.ref || c.id}
                </span>
                <span className="font-mono text-[10px] uppercase tracking-[0.12em] text-muted">
                  {c.kind?.replace(/_/g, " ") ?? "reference"} · saved {age(c.created_at)}
                </span>
              </li>
            ))}
          </ul>
          <p className="text-xs text-muted">
            The next research run reads these channels as evidence, so what you save here
            steers what it finds.
          </p>
        </section>
      )}

      <div className="grid gap-4 lg:grid-cols-2">
        <section className="flex flex-col gap-3 rounded-md bg-surface p-4 ring-surface">
          <header className="flex items-center justify-between gap-3">
            <h3 className="text-base font-medium">Channels behind the references</h3>
            <span className="font-mono text-xs text-muted">{data?.channels?.length ?? 0}</span>
          </header>
          {data?.channels?.length ? (
            <ul className="flex flex-col divide-y divide-border">
              {(data.channels as DiscoveryChannel[]).map((c) => (
                <li key={c.channel_id || c.channel_title} className="flex flex-col gap-1 py-3 first:pt-0 last:pb-0">
                  <div className="flex items-baseline justify-between gap-3">
                    <p className="truncate text-sm font-medium">{c.channel_title || "Unknown"}</p>
                    <span className="font-mono text-xs text-muted">{c.videos} video{c.videos === 1 ? "" : "s"}</span>
                  </div>
                  <p className="text-xs text-muted">
                    latest {age(c.latest)} · angles {c.families.join(", ") || "—"}
                  </p>
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-sm text-muted">No channels yet.</p>
          )}
        </section>

        <section className="flex flex-col gap-3 rounded-md bg-surface p-4 ring-surface">
          <header className="flex items-center justify-between gap-3">
            <h3 className="text-base font-medium">Channel memory</h3>
            <span className="font-mono text-xs text-muted">{memory.length}</span>
          </header>
          {memory.length ? (
            <ul className="flex flex-col gap-2">
              {memory.map((m, i) => (
                <li key={i} className="flex flex-col gap-0.5 text-sm">
                  <span className="font-mono text-[10px] uppercase tracking-[0.12em] text-muted">
                    {m.kind}
                  </span>
                  <span>{m.text}</span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-sm text-muted">
              Nothing recorded yet. Use “More like this” on a reference and the
              lab will steer toward it.
            </p>
          )}
        </section>

        <section className="flex flex-col gap-3 rounded-md bg-surface p-4 ring-surface">
          <header className="flex items-center justify-between gap-3">
            <h3 className="text-base font-medium">Stored concepts</h3>
            <span className="font-mono text-xs text-muted">{candidates.length}</span>
          </header>
          <p className="text-xs text-muted">
            Written the moment the model returns them. “Unvalidated” means nothing
            has judged them yet — they are not recommendations.
          </p>
          {candidates.length ? (
            <ul className="flex flex-col gap-2">
              {candidates.slice(0, 8).map((c) => (
                <li key={c.id} className="flex flex-col gap-1">
                  <div className="flex items-start justify-between gap-2">
                    <span className="line-clamp-2 text-sm font-medium">{c.title}</span>
                    <Badge tone={c.validation === "valid" ? "success"
                      : c.validation === "rejected" ? "danger" : "muted"}>
                      {c.validation}
                    </Badge>
                  </div>
                  {c.premise && (
                    <span className="line-clamp-2 text-xs text-muted">{c.premise}</span>
                  )}
                  <span className="font-mono text-[10px] uppercase tracking-[0.12em] text-muted">
                    {c.stage}{c.archetype ? ` · ${c.archetype}` : ""}
                    {c.effort ? ` · ${c.effort}` : ""}
                  </span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-sm text-muted">
              None stored yet. Run research and every premise and concept is kept
              here even if a later stage fails.
            </p>
          )}
        </section>

        <section className="flex flex-col gap-3">
          <h3 className="text-base font-medium">Research briefs</h3>
          {data?.briefs?.length ? (
            data.briefs.map((b) => <BriefPanel key={b.topic_id} brief={b} />)
          ) : (
            <WorkEmpty
              title="No brief yet"
              body="A brief is written after a research run, summarising what the references show and what they cannot."
            />
          )}
        </section>
      </div>

      <div className="flex flex-wrap gap-2">
        <Link href={`/research?channel_id=${channelId}`}>
          <Button variant="outline">
            <Icon name="search" className="h-4 w-4" /> Research similar topics
          </Button>
        </Link>
        <Link href="/lab">
          <Button variant="outline">
            <Icon name="spark" className="h-4 w-4" /> Develop an original concept
          </Button>
        </Link>
        <Link href="/production">
          <Button variant="outline">
            <Icon name="film" className="h-4 w-4" /> Production workspace
          </Button>
        </Link>
      </div>

      <Dialog open={!!saving} onClose={() => setSaving(null)} title="Save this reference">
        {saving && (
          <div className="flex flex-col gap-3">
            <p className="text-sm">{saving.title}</p>
            <p className="text-xs text-muted">
              Saved references are added to one of this channel&apos;s reference
              channels, so the next research run reads them as evidence.
            </p>
            {references.length ? (
              <ul className="flex flex-col gap-1.5">
                {references.map((r) => (
                  <li key={r.id}>
                    <Button
                      variant="outline"
                      size="sm"
                      className="w-full justify-start"
                      onClick={() => void saveTo(r.id)}
                    >
                      {r.display_name || r.resolved_handle || r.ref || r.id}
                    </Button>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-sm text-muted">
                No reference channel yet — add one first.
              </p>
            )}
            <Button variant="ghost" size="sm" onClick={() => setAddingReference(true)}>
              <Icon name="plus" className="h-3.5 w-3.5" /> Add a reference channel
            </Button>
          </div>
        )}
      </Dialog>

      <Dialog
        open={addingReference}
        onClose={() => setAddingReference(false)}
        title="Add a reference channel"
      >
        <form onSubmit={addReferenceChannel} className="flex flex-col gap-3">
          <Field label="Channel link or handle">
            <Input name="ref" placeholder="@handle or youtube.com/@handle" />
          </Field>
          <Field label="Display name (optional)">
            <Input name="name" placeholder="How it should appear" />
          </Field>
          <Button type="submit">Add reference</Button>
        </form>
      </Dialog>
    </div>
  );
}

function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <label className="flex flex-col gap-1.5">
      <span className="folio">{label}</span>
      {children}
    </label>
  );
}
