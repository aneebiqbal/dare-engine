"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, ApiError } from "@/lib/api";
import { dashboardApi, type DashboardData } from "@/lib/dashboard-api";
import { ago, researchApi, type BoardCard, type IdeaSummary } from "@/lib/research-api";
import { useActivityControl, useActivityFeed } from "@/components/activity-provider";
import { AttentionSection, InlineError, Welcome } from "@/components/dashboard-sections";
import { AutonomousControls } from "@/components/autonomous-controls";
import { Block, Go, Ledger, LedgerRow, PageHead } from "@/components/dash/kit";
import { BrainCanvas } from "@/components/landing/brain-canvas";
import { useThemeTone } from "@/components/theme";
import { Button, Skeleton, useToast } from "@/components/ui";
import {
  ChannelSwitch,
  FactList,
  IdeaStatus,
  QualityLabel,
  RejectDialog,
  evidenceLine,
  ideaFacts,
  isOpen,
  useChannelChoice,
  useIdeaActions,
  useIdeaDetail,
  type IdeaActionName,
  type IdeaActions,
} from "./idea-parts";

/**
 * The creator's desk at `/`: one question, "what should I create next?".
 *
 * One recommendation at a time, for one channel at a time. What is running,
 * and Pause / Stop / Resume, live in the Activity panel and are not repeated
 * here. The shell's activity feed already polls; this page reads the full
 * dashboard once and again whenever that feed reports a change.
 */

const time = (i: Pick<IdeaSummary, "created_at">) => (i.created_at ? Date.parse(i.created_at) || 0 : 0);

/** Qualified ideas first (best score, then newest), then exploratory, newest first. */
function rank(ideas: IdeaSummary[]): IdeaSummary[] {
  return [...ideas].sort(
    (a, b) =>
      Number(b.recommended) - Number(a.recommended) ||
      (a.recommended && b.recommended ? (b.score ?? -Infinity) - (a.score ?? -Infinity) : 0) ||
      time(b) - time(a),
  );
}

function greeting(name: string | null, hour: number | null): string {
  const first = (name ?? "").trim().split(/\s+/)[0];
  const part = hour == null ? "Hello" : hour < 5 ? "Still up" : hour < 12 ? "Good morning" : hour < 18 ? "Good afternoon" : "Good evening";
  return first ? `${part}, ${first}` : part;
}

function describe(e: unknown): string {
  if (e instanceof ApiError && e.status === 404) return "Today is not available on this server yet (404).";
  return `Today did not load${e instanceof Error && e.message ? `: ${e.message}` : "."}`;
}

export function CreatorToday({ displayName }: { displayName: string | null }) {
  const toast = useToast();
  const router = useRouter();
  const tone = useThemeTone();
  const feed = useActivityFeed();
  const control = useActivityControl();

  const [data, setData] = useState<DashboardData | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [ideas, setIdeas] = useState<IdeaSummary[] | null>(null);
  const [ideasError, setIdeasError] = useState<string | null>(null);
  const [board, setBoard] = useState<BoardCard[] | null>(null);
  const [dismissed, setDismissed] = useState<Set<string>>(new Set());
  const [rejecting, setRejecting] = useState<IdeaSummary | null>(null);
  const [starting, setStarting] = useState(false);
  const [boardBusy, setBoardBusy] = useState<string | null>(null);
  // Rendered on the client only, so the server and the browser agree.
  const [hour, setHour] = useState<number | null>(null);
  useEffect(() => setHour(new Date().getHours()), []);

  const channels = useMemo(() => data?.channels ?? [], [data]);
  const fallback = useMemo(
    () => (channels.find((c) => c.ideas_total > 0) ?? channels[0])?.id ?? null,
    [channels],
  );
  const [channelId, chooseChannel] = useChannelChoice(channels, fallback);
  const channel = channels.find((c) => c.id === channelId) ?? null;

  const loadData = useCallback(async () => {
    try {
      setData(await dashboardApi.dashboard());
      setLoadError(null);
    } catch (e) {
      setLoadError(describe(e));
    }
    researchApi
      .productionBoard()
      .then((b) => setBoard(b.cards))
      .catch(() => setBoard((prev) => prev ?? []));
  }, []);

  const loadIdeas = useCallback(async (id: string) => {
    try {
      const res = await researchApi.feed({ channelId: id, filter: "latest", limit: 30 });
      setIdeas(res.items);
      setIdeasError(null);
    } catch (e) {
      setIdeasError(e instanceof Error ? e.message : "unavailable");
    }
  }, []);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  useEffect(() => {
    setIdeas(null);
    if (channelId) void loadIdeas(channelId);
  }, [channelId, loadIdeas]);

  // The shell's feed is the poller. When it reports different work or
  // different ideas, re-read once; nothing is polled twice.
  const signature = feed?.snap
    ? `${feed.snap.active.length}|${feed.snap.ideas.map((i) => `${i.id}:${i.display_status}`).join(",")}|${feed.snap.actions.length}`
    : null;
  const seen = useRef<string | null>(null);
  useEffect(() => {
    if (signature == null) return;
    if (seen.current != null && seen.current !== signature) {
      void loadData();
      if (channelId) void loadIdeas(channelId);
    }
    seen.current = signature;
  }, [signature, loadData, loadIdeas, channelId]);

  const refresh = useCallback(() => {
    void loadData();
    if (channelId) void loadIdeas(channelId);
    control?.refresh({ full: true });
  }, [loadData, loadIdeas, channelId, control]);

  const onChanged = useCallback(
    (id: string, action: IdeaActionName) => {
      if (action === "reject") setDismissed((prev) => new Set(prev).add(id));
      refresh();
    },
    [refresh],
  );
  const actions = useIdeaActions(onChanged);

  const ranked = useMemo(
    () => rank((ideas ?? []).filter((i) => isOpen(i) && !dismissed.has(i.id))),
    [ideas, dismissed],
  );
  const hero = ranked[0] ?? null;
  const others = ranked.slice(1, 3);

  const startResearch = async () => {
    if (!channel) return;
    setStarting(true);
    try {
      const res = await dashboardApi.startResearch(channel.id);
      const started = res.runs.filter((r) => !r.duplicate).length;
      if (res.waiting_for_worker) toast(`Research queued for ${channel.name}. It starts when your computer is online.`);
      else if (res.runs.length > 0 && started === 0) toast(`Research is already running for ${channel.name}`);
      else toast(`Research started for ${channel.name}`, "success");
      control?.refresh({ full: true });
    } catch (e) {
      toast(e instanceof Error ? `Research did not start: ${e.message}` : "Research did not start", "danger");
    } finally {
      setStarting(false);
    }
  };

  const runBoard = async (card: BoardCard) => {
    setBoardBusy(card.id);
    try {
      if (card.action.kind === "start") {
        const project = await api.createProjectFromIdea(card.id);
        router.push(`/production/${project.id}`);
        return;
      }
      await researchApi.retryScript(card.id);
      toast("Writing the script. This row updates when it is ready.", "success");
      refresh();
    } catch (e) {
      toast(e instanceof Error ? `Could not ${card.action.label.toLowerCase()}: ${e.message}` : "Action failed", "danger");
    } finally {
      setBoardBusy(null);
    }
  };

  const working = (feed?.snap?.active.length ?? data?.active.length ?? 0) > 0;
  const channelRunning = (channel?.active_runs ?? 0) > 0;
  const firstRun =
    !!data && channels.length === 0 && data.ideas.length === 0 && data.recent.length === 0;
  const upNext = (board ?? [])
    .filter((c) => c.id !== hero?.id && c.lane !== "done" && (!channelId || !c.channel_id || c.channel_id === channelId))
    .slice(0, 3);
  const stoppedRuns = (data?.recent ?? []).some((r) => r.resume);
  const needsYou = (data?.actions.length ?? 0) > 0 || stoppedRuns;

  return (
    <div className="flex flex-col gap-12">
      <PageHead
        index={greeting(displayName, hour)}
        title={
          <>
            What should you create <Highlight>next</Highlight>?
          </>
        }
        actions={
          data && channels.length > 0 ? (
            <ChannelSwitch channels={channels} value={channelId} onChange={(id) => chooseChannel(id)} />
          ) : null
        }
      />

      {loadError && !data ? <InlineError message={loadError} onRetry={() => void loadData()} /> : null}

      {!data && !loadError ? (
        <div className="flex flex-col gap-4" role="status" aria-busy="true" aria-label="Loading today">
          <Skeleton className="h-72" />
          <Skeleton className="h-24" />
        </div>
      ) : null}

      {data && firstRun ? <Welcome worker={data.worker} /> : null}

      {data && !firstRun ? (
        <>
          {data.worker?.paired === false || working ? (
            <div className="-mt-6 flex flex-col gap-2 text-[0.8125rem] leading-[1.5] text-muted">
              {data.worker?.paired === false ? (
                <p>
                  Your computer is not connected, so research and scripts wait.{" "}
                  <Link href="/settings/devices" className="font-medium text-text underline underline-offset-4">
                    Connect it
                  </Link>
                </p>
              ) : null}
              {working ? <p>The Brain is working. Follow it, pause it or stop it in Activity.</p> : null}
            </div>
          ) : null}

          {channels.length === 0 ? (
            <EmptyDesk
              tone={tone}
              line="You have ideas here, but no channel of your own yet. Add one and the Brain researches for it."
              action={
                <Go href="/channels/new" variant="primary" size="lg">
                  Add a channel
                </Go>
              }
            />
          ) : ideasError && !ideas ? (
            <InlineError
              message={`Ideas did not load: ${ideasError}`}
              onRetry={() => channelId && void loadIdeas(channelId)}
            />
          ) : !ideas ? (
            <Skeleton className="h-72" />
          ) : hero ? (
            <Hero
              key={hero.id}
              idea={hero}
              actions={actions}
              onReject={() => setRejecting(hero)}
              onOpen={() => void researchApi.markSeen(hero.id).catch(() => {})}
            />
          ) : (
            <EmptyDesk
              tone={tone}
              line={
                channelRunning
                  ? `Research is running for ${channel?.name ?? "this channel"}. The first idea lands here when it is ready.`
                  : `No open ideas for ${channel?.name ?? "this channel"} yet. Run research and the best one lands here.`
              }
              action={
                channelRunning ? (
                  <Go href="/research" variant="ghost" size="lg">
                    Open research
                  </Go>
                ) : (
                  <Button size="lg" onClick={() => void startResearch()} disabled={starting}>
                    {starting ? "Starting…" : "Run research"}
                  </Button>
                )
              }
            />
          )}

          {others.length > 0 ? (
            <Block
              index="Also worth a look"
              title="Two more, if that one is not it"
              aside={
                <Link href="/ideas" className="font-medium text-text underline underline-offset-4">
                  All ideas
                </Link>
              }
            >
              <Ledger label="More ideas">
                {others.map((i) => (
                  <LedgerRow
                    key={i.id}
                    href={`/research/ideas/${i.id}`}
                    title={i.title}
                    detail={[evidenceLine(i), ago(i.created_at)].filter(Boolean).join(" · ")}
                    lead={<QualityLabel recommended={i.recommended} />}
                    actions={<Go href={`/research/ideas/${i.id}`}>View idea</Go>}
                  />
                ))}
              </Ledger>
            </Block>
          ) : null}

          {needsYou ? (
            <div className="border-t-[1.5px] border-text pt-5">
              <AttentionSection actions={data.actions} recent={data.recent} onChanged={refresh} />
            </div>
          ) : null}

          {upNext.length > 0 ? (
            <Block
              index="Production"
              title="Up next"
              aside={
                <Link href="/production" className="font-medium text-text underline underline-offset-4">
                  Production board
                </Link>
              }
            >
              <Ledger label="Up next in production">
                {upNext.map((c) => (
                  <LedgerRow
                    key={c.id}
                    href={c.project_only ? (c.project ? `/production/${c.project.id}` : "/production") : `/research/ideas/${c.id}`}
                    title={c.title}
                    detail={c.blockers.length ? c.blockers.join(", ") : undefined}
                    actions={
                      c.action.kind === "link" && c.action.href ? (
                        <Go href={c.action.href}>{c.action.label}</Go>
                      ) : c.action.kind === "start" || c.action.kind === "post" ? (
                        <Button variant="ghost" size="sm" disabled={boardBusy === c.id} onClick={() => void runBoard(c)}>
                          {boardBusy === c.id ? "Working…" : c.action.label}
                        </Button>
                      ) : (
                        <span className="text-[0.8125rem] text-muted">{c.action.label}</span>
                      )
                    }
                  />
                ))}
              </Ledger>
            </Block>
          ) : null}

          {hero && !channelRunning ? (
            <p className="text-[0.8125rem] leading-[1.5] text-muted">
              Want fresh ones for {channel?.name ?? "this channel"}?{" "}
              <button
                type="button"
                onClick={() => void startResearch()}
                disabled={starting}
                className="font-medium text-text underline underline-offset-4 disabled:opacity-50"
              >
                {starting ? "Starting…" : "Run research"}
              </button>
            </p>
          ) : null}
        </>
      ) : null}

      {/* The operating mode and the machine's real resources, for every creator
          including a first-run one — the person who most needs to turn
          autonomy on cannot be the one who cannot see the control. */}
      {data ? <AutonomousControls /> : null}

      <RejectDialog idea={rejecting} actions={actions} onClose={() => setRejecting(null)} />
    </div>
  );
}

/**
 * The highlighter mark. `/` also loads the launch stylesheet (for the
 * signed-out front door), whose unscoped `.cd-mark::before` reads a variable
 * that only exists under `.cd`, so the shared `Mark` paints nothing on this
 * one route. Same values, drawn with an element instead.
 */
function Highlight({ children }: { children: React.ReactNode }) {
  return (
    <span className="relative z-0 whitespace-nowrap dark:text-hi-ink">
      <span
        aria-hidden
        className="absolute inset-x-[-0.08em] bottom-[4%] top-[12%] -z-10 -rotate-[1.2deg] rounded-[0.12em] bg-hi"
      />
      {children}
    </span>
  );
}

/* ------------------------------------------------------------------- hero */

function Hero({
  idea,
  actions,
  onReject,
  onOpen,
}: {
  idea: IdeaSummary;
  actions: IdeaActions;
  onReject: () => void;
  onOpen: () => void;
}) {
  const { detail, loading, error } = useIdeaDetail(idea.id);
  const facts = detail ? ideaFacts(detail) : [];
  const lead = facts.filter((f) => f.key === "why" || f.key === "angle" || f.key === "premise");
  const rest = facts.filter((f) => !lead.includes(f));
  const scriptReady = idea.script_state === "ready" || (idea.has_script && idea.script_state == null);
  const writing = idea.script_state === "generating";
  const href = `/research/ideas/${idea.id}`;

  return (
    <article
      aria-labelledby={`hero-${idea.id}`}
      className="flex flex-col gap-8 rounded-[20px] border border-border bg-surface p-6 shadow-float animate-pop sm:p-8"
    >
      <div className="flex flex-col gap-4">
        <div className="flex flex-wrap items-center gap-2">
          <QualityLabel recommended={idea.recommended} />
          <IdeaStatus idea={idea} />
          {idea.channel_name ? <span className="folio">{idea.channel_name}</span> : null}
        </div>
        <h2 id={`hero-${idea.id}`} className="app-h2 max-w-[24ch] !text-[clamp(1.6rem,2.6vw,2.25rem)]">
          {idea.title}
        </h2>
        {!idea.recommended ? (
          <p className="max-w-[62ch] text-[0.8125rem] leading-[1.5] text-muted">
            This one has not passed the critic yet. Treat it as a lead, not a recommendation.
          </p>
        ) : null}
      </div>

      {loading && !detail ? (
        <div className="flex flex-col gap-3" role="status" aria-label="Loading the idea">
          <Skeleton className="h-16" />
          <Skeleton className="h-16" />
        </div>
      ) : error && !detail ? (
        <p className="text-[0.8125rem] text-muted">The details did not load ({error}). Open the idea to read it.</p>
      ) : (
        <>
          {lead.length > 0 ? <FactList facts={lead} /> : null}
          {rest.length > 0 ? (
            <div className="border-t border-border pt-6">
              <FactList facts={rest} columns />
            </div>
          ) : null}
        </>
      )}

      <p className="text-[0.8125rem] leading-[1.5] text-muted">
        {evidenceLine(idea, detail)}.{" "}
        <Link href={href} onClick={onOpen} className="font-medium text-text underline underline-offset-4">
          {(idea.evidence_count ?? detail?.sources?.length ?? 0) > 0 ? "Read the evidence" : "Open the idea"}
        </Link>
      </p>

      <div className="flex flex-wrap items-center gap-2 border-t border-border pt-6">
        {scriptReady ? (
          <Button size="lg" disabled={actions.busy !== null} onClick={() => void actions.produce(idea.id)}>
            {actions.is("produce", idea.id) ? "Starting…" : "Start production"}
          </Button>
        ) : (
          <Button size="lg" disabled={writing || actions.busy !== null} onClick={() => void actions.script(idea.id)}>
            {writing ? "Writing the script…" : actions.is("script", idea.id) ? "Starting…" : "Generate script"}
          </Button>
        )}
        <Go href={href} size="sm">
          View idea
        </Go>
        <Button variant="ghost" size="sm" disabled={actions.busy !== null} onClick={() => void actions.deepen(idea.id)}>
          {actions.is("deepen", idea.id) ? "Starting…" : "Research deeper"}
        </Button>
        {scriptReady ? (
          <Button variant="ghost" size="sm" disabled={actions.busy !== null} onClick={() => void actions.script(idea.id)}>
            {actions.is("script", idea.id) ? "Starting…" : "Rewrite script"}
          </Button>
        ) : (
          <Button variant="ghost" size="sm" disabled={actions.busy !== null} onClick={() => void actions.produce(idea.id)}>
            {actions.is("produce", idea.id) ? "Starting…" : "Start production"}
          </Button>
        )}
        <Button variant="danger" size="sm" disabled={actions.busy !== null} onClick={onReject}>
          Not interested
        </Button>
      </div>
    </article>
  );
}

/* ------------------------------------------------------------ empty state */

function EmptyDesk({ tone, line, action }: { tone: "light" | "dark"; line: string; action: React.ReactNode }) {
  return (
    <section className="flex flex-col items-start gap-6 rounded-[20px] border border-border bg-surface p-6 sm:flex-row sm:items-center sm:p-8">
      <BrainCanvas
        variant="network"
        tone={tone}
        className="h-28 w-28 shrink-0 rounded-full border border-border"
        scale={0.5}
        scaleSmall={0.5}
      />
      <div className="flex min-w-0 flex-col items-start gap-5">
        <p className="max-w-[46ch] text-[0.9375rem] leading-[1.55] text-text">{line}</p>
        {action}
      </div>
    </section>
  );
}
