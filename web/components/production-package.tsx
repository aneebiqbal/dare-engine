"use client";

/**
 * Editing hand-off + publishing preparation, and the outcome review.
 *
 * Everything shown comes from stored records (GET /production/ideas/{id}/package):
 * the title and alternatives, description draft, chapters from the beats'
 * planned timings, tags taken from words already in the titles, thumbnail
 * concepts, Shorts candidates and the claims status. The outcome review keeps
 * only numbers and notes the creator types after publishing; blanks stay blank.
 */
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { errorMessage } from "@/lib/research-api";
import { Badge, Button, Card, Notice, Skeleton } from "./ui";
import { productionApi, type ExportPackage, type Outcome } from "./production-api";

const PLATFORMS: [string, string][] = [
  ["youtube_long", "YouTube"],
  ["youtube_shorts", "YouTube Shorts"],
  ["youtube_live", "YouTube Live"],
  ["tiktok", "TikTok"],
  ["instagram_reels", "Instagram Reels"],
];
const PLATFORM_LABEL = Object.fromEntries(PLATFORMS);

const STATUS_TONE: Record<string, "success" | "needs" | "danger" | "muted"> = {
  SUPPORTED: "success",
  PARTIALLY_SUPPORTED: "needs",
  UNSUPPORTED: "danger",
  DISPUTED: "danger",
};

function Copy({ text, label = "Copy" }: { text: string; label?: string }) {
  const [done, setDone] = useState(false);
  return (
    <button
      type="button"
      className="rounded px-2 py-0.5 text-xs text-muted ring-surface hover:bg-surface-2 hover:text-text disabled:opacity-40"
      disabled={!text}
      onClick={async () => {
        try {
          await navigator.clipboard.writeText(text);
          setDone(true);
          setTimeout(() => setDone(false), 1500);
        } catch {
          /* clipboard blocked: the text is selectable */
        }
      }}
    >
      {done ? "Copied" : label}
    </button>
  );
}

function Block({ title, copy, children }: { title: string; copy?: string; children: React.ReactNode }) {
  return (
    <section className="flex flex-col gap-1.5">
      <div className="flex items-center justify-between gap-2">
        <h3 className="folio">{title}</h3>
        {copy !== undefined ? <Copy text={copy} /> : null}
      </div>
      {children}
    </section>
  );
}

/* --------------------------------------------------------- publication */

function RecordPublication({ ideaId, onDone }: { ideaId: string; onDone: () => void }) {
  const [platform, setPlatform] = useState("youtube_long");
  const [url, setUrl] = useState("");
  const [when, setWhen] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  return (
    <form
      className="flex flex-col gap-2"
      onSubmit={async (e) => {
        e.preventDefault();
        setBusy(true);
        setError(null);
        try {
          await productionApi.recordPublication(ideaId, {
            platform,
            url: url.trim() || null,
            published_at: when ? new Date(when).toISOString() : null,
          });
          onDone();
        } catch (err) {
          setError(errorMessage(err, "Could not record the publication"));
        } finally {
          setBusy(false);
        }
      }}
    >
      <p className="text-xs text-muted">
        ClipDesk never publishes for you. Once it is live, record where — the outcome review unlocks after that.
      </p>
      <div className="flex flex-wrap gap-2">
        <select
          value={platform}
          onChange={(e) => setPlatform(e.target.value)}
          aria-label="Platform"
          className="rounded-md bg-surface px-3 py-2 text-sm ring-surface"
        >
          {PLATFORMS.map(([id, label]) => (
            <option key={id} value={id}>
              {label}
            </option>
          ))}
        </select>
        <input
          type="url"
          value={url}
          onChange={(e) => setUrl(e.target.value)}
          placeholder="https://… (the published video)"
          aria-label="Published URL"
          className="min-w-[16rem] flex-1 rounded-md bg-surface px-3 py-2 text-sm ring-surface"
        />
        <input
          type="datetime-local"
          value={when}
          onChange={(e) => setWhen(e.target.value)}
          aria-label="Published at"
          className="rounded-md bg-surface px-3 py-2 text-sm ring-surface"
        />
        <Button size="sm" type="submit" disabled={busy}>
          {busy ? "Saving…" : "Record publication"}
        </Button>
      </div>
      {error ? <p className="text-xs text-danger">{error}</p> : null}
    </form>
  );
}

/* ------------------------------------------------------------- outcome */

const NUMBER_FIELDS: { key: string; label: string; step?: string; max?: number }[] = [
  { key: "views", label: "Views" },
  { key: "watch_time_hours", label: "Watch time (hours)", step: "0.1" },
  { key: "avg_view_duration_seconds", label: "Avg view duration (s)" },
  { key: "avg_percentage_viewed", label: "Avg % viewed", step: "0.1", max: 100 },
  { key: "ctr_percent", label: "Impressions CTR (%)", step: "0.1", max: 100 },
  { key: "likes", label: "Likes" },
  { key: "comments", label: "Comments" },
  { key: "shares", label: "Shares" },
  { key: "subscribers_gained", label: "Subscribers gained" },
];

function OutcomeForm({
  ideaId,
  pkg,
  onSaved,
}: {
  ideaId: string;
  pkg: ExportPackage;
  onSaved: (outcomes: Outcome[]) => void;
}) {
  const [values, setValues] = useState<Record<string, string>>({});
  const [publication, setPublication] = useState(pkg.publications[0]?.id ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const set = (k: string, v: string) => setValues((s) => ({ ...s, [k]: v }));

  return (
    <form
      className="flex flex-col gap-3"
      onSubmit={async (e) => {
        e.preventDefault();
        setBusy(true);
        setError(null);
        const body: Record<string, unknown> = { publication_id: publication || undefined };
        for (const f of NUMBER_FIELDS) if (values[f.key]?.trim()) body[f.key] = values[f.key].trim();
        for (const k of ["what_worked", "what_to_change", "notes"]) if (values[k]?.trim()) body[k] = values[k].trim();
        if (values.measured_at) body.measured_at = new Date(values.measured_at).toISOString();
        try {
          const out = await productionApi.recordOutcome(ideaId, body);
          onSaved(out.outcomes);
          setValues({});
        } catch (err) {
          setError(errorMessage(err, "Could not save the outcome"));
        } finally {
          setBusy(false);
        }
      }}
    >
      <p className="text-xs text-muted">
        Copy the numbers from your analytics. Leave anything you do not have blank — nothing is estimated or filled in.
      </p>
      <div className="flex flex-wrap gap-2">
        <select
          value={publication}
          onChange={(e) => setPublication(e.target.value)}
          aria-label="Publication"
          className="rounded-md bg-surface px-3 py-2 text-sm ring-surface"
        >
          {pkg.publications.map((p) => (
            <option key={p.id} value={p.id}>
              {PLATFORM_LABEL[p.platform] ?? p.platform}
              {p.url ? ` · ${p.url.replace(/^https?:\/\//, "").slice(0, 40)}` : ""}
            </option>
          ))}
        </select>
        <label className="flex items-center gap-2 text-xs text-muted">
          Measured on
          <input
            type="date"
            value={values.measured_at ?? ""}
            onChange={(e) => set("measured_at", e.target.value)}
            className="rounded-md bg-surface px-3 py-2 text-sm text-text ring-surface"
          />
        </label>
      </div>
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
        {NUMBER_FIELDS.map((f) => (
          <label key={f.key} className="flex flex-col gap-1 text-xs text-muted">
            {f.label}
            <input
              type="number"
              inputMode="decimal"
              min={0}
              max={f.max}
              step={f.step ?? "1"}
              value={values[f.key] ?? ""}
              onChange={(e) => set(f.key, e.target.value)}
              className="rounded-md bg-surface px-3 py-2 text-sm text-text ring-surface"
            />
          </label>
        ))}
      </div>
      <div className="grid gap-2 md:grid-cols-3">
        {[
          ["what_worked", "What worked"],
          ["what_to_change", "What to change next time"],
          ["notes", "Other notes"],
        ].map(([k, label]) => (
          <label key={k} className="flex flex-col gap-1 text-xs text-muted">
            {label}
            <textarea
              rows={3}
              dir="auto"
              value={values[k] ?? ""}
              onChange={(e) => set(k, e.target.value)}
              className="rounded-md bg-surface px-3 py-2 text-sm text-text ring-surface"
            />
          </label>
        ))}
      </div>
      <div className="flex items-center gap-3">
        <Button size="sm" type="submit" disabled={busy}>
          {busy ? "Saving…" : "Save outcome review"}
        </Button>
        {error ? <p className="text-xs text-danger">{error}</p> : null}
      </div>
    </form>
  );
}

function OutcomeList({ outcomes }: { outcomes: Outcome[] }) {
  if (!outcomes.length) return null;
  const metric = (o: Outcome) =>
    [
      o.views != null ? `${o.views.toLocaleString()} views` : null,
      o.ctr_percent != null ? `CTR ${o.ctr_percent}%` : null,
      o.avg_view_duration_seconds != null ? `avg ${o.avg_view_duration_seconds}s` : null,
      o.avg_percentage_viewed != null ? `${o.avg_percentage_viewed}% viewed` : null,
      o.watch_time_hours != null ? `${o.watch_time_hours} h watched` : null,
      o.likes != null ? `${o.likes} likes` : null,
      o.comments != null ? `${o.comments} comments` : null,
      o.subscribers_gained != null ? `+${o.subscribers_gained} subs` : null,
    ]
      .filter(Boolean)
      .join(" · ");
  return (
    <ul className="flex flex-col divide-y divide-border">
      {[...outcomes].reverse().map((o) => (
        <li key={o.id} className="py-2 text-sm">
          <p className="font-medium">{metric(o) || "Notes only"}</p>
          <p className="text-xs text-muted">
            {PLATFORM_LABEL[o.platform] ?? o.platform} · entered by you{" "}
            {new Date(o.recorded_at).toLocaleDateString()}
            {o.measured_at ? ` · measured ${new Date(o.measured_at).toLocaleDateString()}` : ""} · script v
            {o.script_version}
          </p>
          {[o.what_worked && `Worked: ${o.what_worked}`, o.what_to_change && `Change: ${o.what_to_change}`, o.notes]
            .filter(Boolean)
            .map((t) => (
              <p key={t as string} dir="auto" className="text-xs">
                {t}
              </p>
            ))}
        </li>
      ))}
    </ul>
  );
}

/* --------------------------------------------------------------- view */

export function ProductionPackage({ ideaId }: { ideaId: string }) {
  const [pkg, setPkg] = useState<ExportPackage | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setPkg(await productionApi.pkg(ideaId));
      setError(null);
    } catch (e) {
      setError(errorMessage(e, "Could not load the export package"));
    }
  }, [ideaId]);
  useEffect(() => {
    void load();
  }, [load]);

  if (!pkg) return error ? <Notice tone="warn">{error}</Notice> : <Skeleton className="h-64" />;

  const tags = pkg.tags.join(", ");
  const statusEntries = Object.entries(pkg.claims.by_status);

  return (
    <div className="flex flex-col gap-4">
      {error ? <Notice tone="warn">{error}</Notice> : null}

      <Card>
        <div className="mb-3 flex flex-wrap items-center gap-2">
          <h2 className="text-sm font-semibold">Claims status</h2>
          <Badge tone={pkg.claims.open.length ? "danger" : "success"}>
            {pkg.claims.readiness.replace(/_/g, " ").toLowerCase()}
          </Badge>
          <Badge tone={pkg.approved ? "success" : "needs"}>
            {pkg.approved ? `script v${pkg.script_version} approved` : "current script not approved"}
          </Badge>
        </div>
        {statusEntries.length ? (
          <p className="flex flex-wrap gap-2 text-xs">
            {statusEntries.map(([status, n]) => (
              <Badge key={status} tone={STATUS_TONE[status] ?? "muted"}>
                {n} {status.replace(/_/g, " ").toLowerCase()}
              </Badge>
            ))}
          </p>
        ) : (
          <p className="text-xs text-muted">No claims recorded for this script.</p>
        )}
        {pkg.claims.open.length ? (
          <div className="mt-3">
            <p className="mb-1 text-xs text-danger">Resolve before publishing:</p>
            <ul className="flex list-disc flex-col gap-1 pl-5 text-sm">
              {pkg.claims.open.slice(0, 8).map((c, i) => (
                <li key={i} dir="auto">
                  {c.text} {c.reason ? <span className="text-xs text-muted">— {c.reason}</span> : null}
                </li>
              ))}
            </ul>
            <Link href={`/research/ideas/${ideaId}#claims`} className="mt-2 inline-block text-xs text-accent hover:underline">
              Resolve claims on the idea page →
            </Link>
          </div>
        ) : null}
      </Card>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <h2 className="mb-3 text-sm font-semibold">Publishing preparation</h2>
          <div className="flex flex-col gap-4">
            <Block title="Title" copy={pkg.title ?? ""}>
              <p dir="auto" className="text-sm font-medium">
                {pkg.title}
              </p>
            </Block>
            {pkg.alternative_titles.length ? (
              <Block title="Alternative titles" copy={pkg.alternative_titles.join("\n")}>
                <ol className="list-decimal pl-5 text-sm">
                  {pkg.alternative_titles.map((t) => (
                    <li key={t} dir="auto">
                      {t}
                    </li>
                  ))}
                </ol>
              </Block>
            ) : null}
            <Block title="Description" copy={[pkg.description, pkg.chapters.valid ? pkg.chapters.text : ""].filter(Boolean).join("\n\n")}>
              <p dir="auto" className="whitespace-pre-line text-sm">
                {pkg.description || <span className="text-muted">No description draft yet.</span>}
              </p>
            </Block>
            <Block title="Chapters" copy={pkg.chapters.text}>
              {pkg.chapters.items.length ? (
                <pre dir="auto" className="whitespace-pre-wrap rounded bg-surface-2 p-2 font-mono text-xs">
                  {pkg.chapters.text}
                </pre>
              ) : (
                <p className="text-sm text-muted">No beats to make chapters from.</p>
              )}
              <p className="text-xs text-muted">From the {pkg.chapters.basis}.</p>
              {pkg.chapters.problems.map((p) => (
                <p key={p} className="text-xs text-needs">
                  {p}
                </p>
              ))}
            </Block>
            <Block title="Tags" copy={tags}>
              {pkg.tags.length ? (
                <p className="flex flex-wrap gap-1.5">
                  {pkg.tags.map((t) => (
                    <span key={t} dir="auto" className="rounded bg-surface-2 px-2 py-0.5 text-xs">
                      {t}
                    </span>
                  ))}
                </p>
              ) : (
                <p className="text-sm text-muted">No tags.</p>
              )}
              <p className="text-xs text-muted">Words taken from the titles and the software the script uses. Edit before use.</p>
            </Block>
            <Block title="Thumbnail concepts">
              {pkg.thumbnail_concepts.length ? (
                <ul className="list-disc pl-5 text-sm">
                  {pkg.thumbnail_concepts.map((t) => (
                    <li key={t} dir="auto">
                      {t}
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="text-sm text-muted">No thumbnail concept in the script.</p>
              )}
            </Block>
          </div>
        </Card>

        <Card>
          <h2 className="mb-3 text-sm font-semibold">Editing hand-off</h2>
          <div className="flex flex-col gap-4">
            <Block title="Cut in this order" copy={pkg.handoff.cut_order.join("\n")}>
              <ol className="list-decimal pl-5 text-sm">
                {pkg.handoff.cut_order.map((b, i) => (
                  <li key={i} dir="auto">
                    {b}
                  </li>
                ))}
              </ol>
            </Block>
            {pkg.handoff.important_moments.length ? (
              <Block title="Important moments">
                <ul className="list-disc pl-5 text-sm">
                  {pkg.handoff.important_moments.map((m, i) => (
                    <li key={i} dir="auto">
                      {m}
                    </li>
                  ))}
                </ul>
              </Block>
            ) : null}
            <Block title="Rhythm and captions">
              <p className="text-sm">{pkg.handoff.visual_rhythm}</p>
              <p className="text-sm">{pkg.handoff.captions}</p>
            </Block>
            <Block title="Delivery">
              <ul className="text-sm">
                {Object.entries(pkg.handoff.delivery)
                  .filter(([, v]) => v)
                  .map(([k, v]) => (
                    <li key={k}>
                      <span className="text-muted">{k.replace(/_/g, " ")}:</span> {v}
                    </li>
                  ))}
              </ul>
            </Block>
            <Block title={`Shorts candidates (${pkg.shorts_candidates.length})`}>
              {pkg.shorts_candidates.length ? (
                <ul className="flex flex-col gap-2 text-sm">
                  {pkg.shorts_candidates.map((s, i) => (
                    <li key={i}>
                      <p dir="auto" className="font-medium">
                        {s.title || s.hook}
                      </p>
                      <p dir="auto" className="text-xs text-muted">
                        {s.from_beat ? `From “${s.from_beat}”. ` : ""}
                        {s.hook}
                      </p>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="text-sm text-muted">The script proposes no Shorts.</p>
              )}
              {pkg.project ? (
                <p className="text-xs text-muted">
                  {pkg.project.clips.total
                    ? `${pkg.project.clips.ready} of ${pkg.project.clips.total} clips from the recording are ready — see the Shorts tab.`
                    : "Clips from the recording appear in the Shorts tab after analysis."}
                </p>
              ) : null}
            </Block>
          </div>
        </Card>
      </div>

      <Card>
        <h2 className="mb-2 text-sm font-semibold">Before you publish</h2>
        <ul className="grid gap-1 text-sm sm:grid-cols-2">
          {[...pkg.publication_checklist, ...pkg.disclosure_checklist].map((item) => (
            <li key={item} className="flex gap-2">
              <span aria-hidden className="text-muted">
                ☐
              </span>
              {item}
            </li>
          ))}
        </ul>
      </Card>

      <Card>
        <h2 className="mb-2 text-sm font-semibold">Published</h2>
        {pkg.publications.length ? (
          <ul className="mb-3 flex flex-col gap-1 text-sm">
            {pkg.publications.map((p) => (
              <li key={p.id}>
                {PLATFORM_LABEL[p.platform] ?? p.platform}
                {p.url ? (
                  <>
                    {" · "}
                    <a href={p.url} target="_blank" rel="noreferrer" className="text-accent hover:underline">
                      {p.url}
                    </a>
                  </>
                ) : null}
                <span className="text-xs text-muted">
                  {p.published_at ? ` · ${new Date(p.published_at).toLocaleString()}` : ""} · script v{p.version}
                </span>
              </li>
            ))}
          </ul>
        ) : null}
        <RecordPublication ideaId={ideaId} onDone={load} />
      </Card>

      <Card>
        <h2 className="mb-2 text-sm font-semibold">Outcome review</h2>
        {pkg.can_record_outcome ? (
          <div className="flex flex-col gap-4">
            <OutcomeForm ideaId={ideaId} pkg={pkg} onSaved={(outcomes) => setPkg({ ...pkg, outcomes })} />
            <OutcomeList outcomes={pkg.outcomes} />
          </div>
        ) : (
          <p className="text-sm text-muted">Record the publication above first; then enter how the video actually did.</p>
        )}
      </Card>
    </div>
  );
}
