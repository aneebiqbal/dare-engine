"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  api,
  type Claim,
  type CreatorOverview,
  type Topic,
  type TopicRun,
  type VideoIdea,
  type VideoScript,
} from "@/lib/api";
import {
  Badge,
  Button,
  Card,
  Dialog,
  Eyebrow,
  Field,
  Input,
  Notice,
  PageState,
  Select,
  Textarea,
  useToast,
} from "@/components/ui";
import { LiveDot, Section, WorkHeader } from "@/components/work";
import { CreatorProfile } from "./creator-profile";

const STAGE_ORDER = [
  "plan", "retrieve", "demand", "cluster", "gap", "qualify", "ideate",
  "angle", "gate", "script", "validate", "save",
];

// Mirrors the backend transition table; publishing is never automatic.
export const PRODUCTION_NEXT: Record<string, string[]> = {
  // Rejecting is the idea's own Reject button (status), not a production stage.
  idea: ["approved", "archived"],
  approved: ["assigned", "ready_to_record", "archived"],
  assigned: ["preparing", "ready_to_record", "archived"],
  preparing: ["ready_to_record", "archived"],
  ready_to_record: ["recorded", "archived"],
  recorded: ["editing", "archived"],
  editing: ["review_required", "archived"],
  review_required: ["ready_to_publish", "changes_requested", "archived"],
  changes_requested: ["editing", "archived"],
  ready_to_publish: ["published", "archived"],
  published: ["learning", "archived"],
  learning: ["archived"],
  archived: ["idea"],
};

type Run = TopicRun & {
  checkpoints: string[];
  job_id: string | null;
  cancel_requested: boolean;
};

function claimTone(status?: string): "success" | "danger" | "needs" | "muted" | "accent" {
  switch (status) {
    case "SUPPORTED":
      return "success";
    case "PARTIALLY_SUPPORTED":
      return "accent";
    case "CREATOR_VERIFICATION_REQUIRED":
      return "needs";
    default:
      return "danger";
  }
}

type AppliedRule = {
  slug: string;
  version: number;
  statement: string;
  source_urls: string[];
  enforcement_type: string;
};

export const REJECTION_REASONS: Record<string, string> = {
  not_relevant_to_my_audience: "Not relevant to my audience",
  already_covered_this: "Already covered this",
  too_generic: "Too generic",
  too_difficult_to_produce: "Too difficult to produce",
  wrong_format: "Wrong format",
  weak_opening: "Weak opening",
  weak_payoff: "Weak payoff",
  not_original_enough: "Not original enough",
  incorrect_information: "Incorrect information",
  other: "Other",
};

const CLAIM_ACTION_LABELS: Record<string, string> = {
  creator_supplied: "Creator-supplied",
  personally_verified: "Personally verified",
  opinion_hypothesis: "Opinion / hypothesis",
  removed: "Will remove it",
};

function ClaimList({ claims }: { claims: Claim[] }) {
  if (!claims.length) return <p className="text-xs text-muted">No factual claims were asserted.</p>;
  return (
    <ul className="flex flex-col gap-2">
      {claims.map((claim, i) => (
        <li key={i} className="rounded-md bg-surface-2 p-3 ring-surface">
          <div className="flex flex-wrap items-start justify-between gap-2">
            <p className="text-sm text-text">{claim.text}</p>
            <Badge tone={claimTone(claim.status)}>{claim.status ?? "UNCHECKED"}</Badge>
          </div>
          {claim.reason ? <p className="mt-1 text-xs text-muted">{claim.reason}</p> : null}
          {claim.source_ids?.length ? (
            <p className="mt-1 font-mono text-[10px] text-muted">
              cites {claim.source_ids.join(", ")}
            </p>
          ) : null}
        </li>
      ))}
    </ul>
  );
}

export function DossierPreview({ dossier }: { dossier: Record<string, unknown> }) {
  const brief = (dossier.executive_brief || {}) as Record<string, unknown>;
  const why = (dossier.why_this_video || {}) as Record<string, unknown>;
  const creative = (dossier.creative_direction || {}) as Record<string, unknown>;
  const script = (dossier.recording_script || {}) as Record<string, unknown>;
  const fact = (dossier.fact_checking || {}) as Record<string, unknown>;
  const beats = (script.beats || []) as { beat?: string; narration?: string; visual?: string }[];
  const verified = (fact.verified_claims || []) as { text?: string; status?: string }[];
  const unresolved = (fact.unresolved_claims || []) as { text?: string; status?: string }[];
  return (
    <div className="flex flex-col gap-3 rounded-md bg-surface-2 p-3 text-xs ring-surface">
      <div>
        <span className="font-mono text-[10px] uppercase tracking-[0.14em] text-muted">Objective</span>
        <p>{String(brief.objective || "—")}</p>
      </div>
      <div>
        <span className="font-mono text-[10px] uppercase tracking-[0.14em] text-muted">Audience problem</span>
        <p>{String(why.audience_problem || "—")}</p>
      </div>
      <div>
        <span className="font-mono text-[10px] uppercase tracking-[0.14em] text-muted">Premise</span>
        <p>{String(why.premise || "—")}</p>
      </div>
      <div>
        <span className="font-mono text-[10px] uppercase tracking-[0.14em] text-muted">Recording script</span>
        <ol className="ml-4 list-decimal gap-1">
          {beats.map((beat, i) => (
            <li key={i} className="mb-2">
              <strong>{beat.beat}</strong>
              <p className="whitespace-pre-line">{beat.narration}</p>
              {beat.visual ? <p className="text-muted">Show. {beat.visual}</p> : null}
            </li>
          ))}
        </ol>
      </div>
      <div>
        <span className="font-mono text-[10px] uppercase tracking-[0.14em] text-muted">Fact check</span>
        {unresolved.length ? (
          <p className="text-danger">
            {unresolved.length} unresolved claim(s):{" "}
            {unresolved.map((c) => c.text).join(" · ")}
          </p>
        ) : (
          <p>{verified.length} verified claim(s)</p>
        )}
      </div>
    </div>
  );
}

// The idea detail. Rendered as a dialog inside Create, or inline (`inline`)
// as the body of the /research/ideas/[id] page.
export function IdeaDialog({
  idea,
  onClose,
  onChanged,
  onDeepen,
  inline = false,
  hideTitle = false,
}: {
  idea: VideoIdea;
  onClose: () => void;
  onChanged: () => void;
  onDeepen?: (idea: VideoIdea) => void;
  inline?: boolean;
  /** The host page already renders the idea's title as its h1. */
  hideTitle?: boolean;
}) {
  const toast = useToast();
  const [detail, setDetail] = useState(idea);
  const [viewVersion, setViewVersion] = useState<number | null>(null);
  const [editing, setEditing] = useState(false);
  const [busy, setBusy] = useState(false);
  const [claimFreeReason, setClaimFreeReason] = useState("");
  const [rejectReason, setRejectReason] = useState("");
  const [notice, setNotice] = useState<string | null>(null);
  const [showDossier, setShowDossier] = useState(false);
  const [dossier, setDossier] = useState<Record<string, unknown> | null>(null);
  const [publishing, setPublishing] = useState<Record<string, unknown> | null>(null);
  const [showPublishing, setShowPublishing] = useState(false);
  const [pubPlatform, setPubPlatform] = useState("youtube_long");
  const [pubUrl, setPubUrl] = useState("");
  const [team, setTeam] = useState<{ id: string; email: string; display_name: string | null; role: string }[]>([]);
  const [assignee, setAssignee] = useState("");
  const [dueDate, setDueDate] = useState("");
  const [priority, setPriority] = useState("medium");
  const [role, setRole] = useState<string>("");
  const canAssign = role === "admin" || role === "director" || role === "editor";
  // Secondary data, each loaded only when it is needed and never blocking the
  // idea itself: old script versions (when one is picked), repair suggestions
  // (only if a claim is unresolved) and the team (only when assignable).
  type FullVersions = NonNullable<VideoIdea["versions"]>;
  const [fullVersions, setFullVersions] = useState<FullVersions | null>(null);
  const [hints, setHints] = useState<NonNullable<VideoIdea["repair_hints"]> | null>(null);
  const repairHints = hints ?? detail.repair_hints;
  const hasBlocking = Boolean(detail.blocking_claims?.length);

  const shown: VideoScript | null =
    viewVersion === null
      ? detail.script
      : ((fullVersions ?? detail.versions)?.find((v) => v.version === viewVersion)?.script ??
        detail.script);
  const shownClaims = viewVersion === null ? detail.claims : [];
  const current = detail.current_version;
  const appliedRules = (detail as unknown as { rules?: AppliedRule[] }).rules;
  const readiness = (
    detail as unknown as {
      readiness?:
        | "READY_WITH_VERIFIED_CLAIMS"
        | "READY_WITH_CREATOR_VERIFIED_INFORMATION"
        | "NEEDS_FACT_CHECK"
        | "BLOCKED"
        | "NEEDS_REVALIDATION";
    }
  ).readiness;

  useEffect(() => {
    // The detail response says who is viewing, so one request opens the page.
    // A caller that already fetched the detail (the idea page) is not asked to
    // wait for a second copy of it.
    type Detailed = VideoIdea & { readiness?: string; viewer?: { role?: string } };
    const applyRole = (d: Detailed) => {
      if (d.viewer?.role) setRole(d.viewer.role);
      else api.me().then((r) => setRole(r.user.role)).catch(() => {});
    };
    const given = idea as Detailed;
    if (given.readiness && given.viewer?.role) {
      applyRole(given);
      return;
    }
    api
      .idea(idea.id)
      .then((d) => {
        setDetail(d);
        applyRole(d as Detailed);
      })
      .catch(() => applyRole(given));
  }, [idea.id]); // eslint-disable-line react-hooks/exhaustive-deps

  // Assignment is only possible for an approved idea, so the team list is not
  // requested before then.
  const wantsTeam = canAssign && detail.status === "approved";
  useEffect(() => {
    if (!wantsTeam || team.length) return;
    api.team().then((r) => setTeam(r.items)).catch(() => {});
  }, [wantsTeam]); // eslint-disable-line react-hooks/exhaustive-deps

  // Repair suggestions re-run the validator server-side, so they are fetched in
  // the background and only when a claim is actually unresolved.
  useEffect(() => {
    setHints(null);
    if (!hasBlocking) return;
    let live = true;
    api
      .ideaRepairHints(detail.id)
      .then((r) => {
        if (live) setHints(r.items);
      })
      .catch(() => {});
    return () => {
      live = false;
    };
  }, [detail.id, detail.current_version, hasBlocking]);

  async function pickVersion(value: string) {
    if (value === "current") {
      setViewVersion(null);
      return;
    }
    const wanted = Number(value);
    if (!fullVersions) {
      try {
        setFullVersions((await api.ideaVersions(detail.id)).items);
      } catch (e) {
        setNotice(e instanceof Error ? e.message : "Could not load that version");
        return;
      }
    }
    setViewVersion(wanted);
  }

  async function loadDossier() {
    if (showDossier) {
      setShowDossier(false);
      return;
    }
    setShowDossier(true);
    if (dossier) return;
    try {
      setDossier(await api.dossier(detail.id));
    } catch (e) {
      setNotice(e instanceof Error ? e.message : "Could not load the dossier");
    }
  }

  async function assign() {
    if (!assignee) {
      setNotice("Choose a creator or editor to assign.");
      return;
    }
    setBusy(true);
    setNotice(null);
    try {
      const updated = await api.assignIdea(detail.id, {
        assignee_id: assignee,
        due_date: dueDate || undefined,
        priority,
      });
      setDetail(updated);
      onChanged();
      toast("Assigned", "success");
    } catch (e) {
      setNotice(e instanceof Error ? e.message : "Assignment failed");
    } finally {
      setBusy(false);
    }
  }

  async function loadPublishing() {
    if (showPublishing) {
      setShowPublishing(false);
      return;
    }
    setShowPublishing(true);
    if (publishing) return;
    try {
      setPublishing(await api.publishing(detail.id));
    } catch (e) {
      setNotice(e instanceof Error ? e.message : "Could not load the publishing package");
    }
  }

  async function recordPublication() {
    setBusy(true);
    setNotice(null);
    try {
      const updated = await api.recordPublication(detail.id, {
        platform: pubPlatform,
        url: pubUrl || undefined,
      });
      setPublishing(updated);
      setPubUrl("");
      toast("Publication recorded", "success");
    } catch (e) {
      setNotice(e instanceof Error ? e.message : "Could not record the publication");
    } finally {
      setBusy(false);
    }
  }

  async function patch(fields: Record<string, unknown>) {
    setBusy(true);
    setNotice(null);
    try {
      const updated = await api.updateIdea(detail.id, fields);
      setDetail(updated);
      onChanged();
      toast("Saved", "success");
    } catch (e) {
      const message = e instanceof Error ? e.message : "Save failed";
      setNotice(message);
      toast(message, "danger");
    } finally {
      setBusy(false);
    }
  }

  async function setStatus(status: string) {
    await patch({ status });
  }

  async function resolveClaim(text: string, action: string, evidenceIds: string[] = []) {
    await patch({ claim_actions: [{ text, action, ...(evidenceIds.length ? { evidence_ids: evidenceIds } : {}) }] });
  }

  function updateBeat(index: number, field: keyof VideoScript["narrative"][number], value: string) {
    if (!shown) return;
    const narrative = shown.narrative.map((beat, i) =>
      i === index
        ? { ...beat, [field]: field === "duration_seconds" ? Number(value) : value }
        : beat,
    );
    setDetail({ ...detail, script: { ...shown, narrative } });
  }

  return (
    <IdeaFrame inline={inline} hideTitle={hideTitle} onClose={onClose} title={detail.title}>
      <div className={inline ? "flex flex-col gap-4" : "flex max-h-[75vh] flex-col gap-4 overflow-y-auto pr-1"}>
        <div className="flex flex-wrap items-center gap-2">
          <Badge tone={detail.status === "approved" ? "success" : detail.status === "rejected" ? "danger" : "accent"}>
            {detail.status}
          </Badge>
          {readiness ? (
            <Badge
              tone={
                readiness === "READY_WITH_VERIFIED_CLAIMS"
                  ? "success"
                  : readiness === "BLOCKED" || readiness === "NEEDS_REVALIDATION"
                    ? "danger"
                    : readiness === "READY_WITH_CREATOR_VERIFIED_INFORMATION"
                      ? "accent"
                      : "needs"
              }
            >
              {readiness.replace(/_/g, " ").toLowerCase()}
            </Badge>
          ) : null}
          {detail.editorial?.score != null ? (
            <Badge tone="muted">editorial {detail.editorial.score.toFixed(0)}/100</Badge>
          ) : null}
          <Badge tone="muted">v{detail.current_version}</Badge>
          {detail.versions && detail.versions.length > 1 ? (
            <Select
              aria-label="Script version"
              value={String(viewVersion ?? current)}
              onChange={(e) => void pickVersion(e.target.value)}
              className="ml-auto"
            >
              <option value="current">current</option>
              {detail.versions.map((v) => (
                <option key={v.id} value={String(v.version)}>
                  v{v.version}
                </option>
              ))}
            </Select>
          ) : null}
          {onDeepen && detail.topic_id ? (
            <Button size="sm" variant="outline" disabled={busy} onClick={() => onDeepen(detail)}>
              Deepen research
            </Button>
          ) : null}
        </div>

        {notice ? <Notice tone="warn">{notice}</Notice> : null}
        {detail.blocking_claims?.length ? (
          <Notice tone="warn">
            {detail.blocking_claims.length} claim(s) still need correction before this can be
            approved.
          </Notice>
        ) : null}

        {detail.editorial?.breakdown && Object.keys(detail.editorial.breakdown).length ? (
          <div className="flex flex-col gap-1 rounded-md bg-surface-2 p-3 ring-surface">
            <span className="font-mono text-[10px] uppercase tracking-[0.16em] text-muted">
              Quality breakdown (deterministic, evidence-rated)
            </span>
            <ul className="flex flex-col gap-2 text-xs">
              {Object.entries(detail.editorial.breakdown).map(([dim, entry]) => (
                <li key={dim} className="flex flex-col gap-0.5">
                  <div className="flex items-baseline justify-between gap-2">
                    <span className="text-muted">{dim.replace(/_/g, " ")}</span>
                    <span className="font-mono">
                      {entry.rating}/4{entry.evidenced ? "" : " · unevidenced"}
                    </span>
                  </div>
                  {entry.anchor_4 ? <p className="text-text">{entry.anchor_4}</p> : null}
                </li>
              ))}
            </ul>
          </div>
        ) : null}

        {detail.editorial_review?.review ? (
          <div className="flex flex-col gap-1 rounded-md bg-surface-2 p-3 ring-surface">
            <span className="font-mono text-[10px] uppercase tracking-[0.16em] text-muted">
              Editorial review (advisory, model-rated)
            </span>
            <div className="grid gap-1 sm:grid-cols-2">
              {Object.entries(
                (detail.editorial_review.review as { ratings?: Record<string, { rating: number; rationale: string }> })
                  .ratings ?? {},
              ).map(([dim, entry]) => (
                <div key={dim} className="flex items-baseline justify-between gap-2 text-xs">
                  <span className="text-muted">{dim}</span>
                  <span className="font-mono">{entry.rating}/4</span>
                </div>
              ))}
            </div>
          </div>
        ) : null}

        {appliedRules?.length ? (
          <div className="flex flex-col gap-1 rounded-md bg-surface-2 p-3 ring-surface">
            <span className="font-mono text-[10px] uppercase tracking-[0.16em] text-muted">
              Applied platform rules (documented, not secret weights)
            </span>
            <ul className="flex flex-col gap-2 text-xs">
              {appliedRules.map((rule) => (
                  <li key={`${rule.slug}-v${rule.version}`}>
                    <span className="font-mono text-muted">
                      {rule.slug} v{rule.version} · {rule.enforcement_type}
                    </span>
                    <p className="text-text">{rule.statement}</p>
                    {rule.source_urls.map((url) => (
                      <a
                        key={url}
                        href={url}
                        target="_blank"
                        rel="noreferrer"
                        className="block truncate text-accent hover:underline"
                      >
                        {url}
                      </a>
                    ))}
                  </li>
                ),
              )}
            </ul>
          </div>
        ) : null}

        <div className="flex flex-col gap-1">
          <span className="font-mono text-[10px] uppercase tracking-[0.16em] text-muted">Hook</span>
          {editing ? (
            <Textarea value={shown?.hook ?? ""} onChange={(e) => setDetail({ ...detail, script: { ...shown!, hook: e.target.value } })} />
          ) : (
            <p className="text-lg font-medium">{shown?.hook}</p>
          )}
        </div>

        <div className="flex flex-col gap-2">
          <div className="flex items-center justify-between">
            <span className="font-mono text-[10px] uppercase tracking-[0.16em] text-muted">
              Narrative
            </span>
            {!editing ? (
              <Button size="sm" variant="outline" onClick={() => setEditing(true)}>
                Edit script
              </Button>
            ) : (
              <div className="flex gap-2">
                <Button size="sm" variant="outline" onClick={() => setEditing(false)}>
                  Cancel
                </Button>
                <Button
                  size="sm"
                  disabled={busy || !shown}
                  onClick={() =>
                    patch({
                      script: shown,
                      title: detail.title,
                      hook: shown?.hook,
                    })
                  }
                >
                  Save new version
                </Button>
              </div>
            )}
          </div>
          {(shown?.narrative ?? []).map((beat, i) => (
            <div key={i} className="rounded-md bg-surface-2 p-3 ring-surface">
              <div className="flex items-center justify-between gap-2">
                <p className="text-xs font-semibold">{beat.beat}</p>
                <span className="font-mono text-[10px] text-muted">
                  {beat.duration_seconds}s
                </span>
              </div>
              {editing ? (
                <>
                  <Textarea
                    className="mt-2"
                    value={beat.narration}
                    onChange={(e) => updateBeat(i, "narration", e.target.value)}
                  />
                  <Input
                    className="mt-2"
                    value={beat.visual}
                    onChange={(e) => updateBeat(i, "visual", e.target.value)}
                  />
                </>
              ) : (
                <>
                  <p className="mt-1 text-sm text-text">{beat.narration}</p>
                  <p className="mt-1 text-xs text-muted">Visual: {beat.visual}</p>
                </>
              )}
            </div>
          ))}
        </div>

        <div className="grid gap-4 sm:grid-cols-2">
          <div>
            <span className="font-mono text-[10px] uppercase tracking-[0.16em] text-muted">
              Shot list
            </span>
            <ul className="mt-2 flex flex-col gap-1 text-sm">
              {(shown?.shot_list ?? []).map((shot, i) => (
                <li key={i}>· {shot}</li>
              ))}
            </ul>
          </div>
          <div>
            <span className="font-mono text-[10px] uppercase tracking-[0.16em] text-muted">
              Claims
            </span>
            <div className="mt-2">
              <ClaimList claims={shownClaims} />
            </div>
            {viewVersion === null && detail.blocking_claims?.length ? (
              <div className="mt-2 flex flex-col gap-2">
                {detail.blocking_claims.map((claim, i) => (
                  <div
                    key={i}
                    className="flex flex-wrap items-center gap-1 rounded-md bg-surface-2 p-2 ring-surface"
                  >
                    <span className="w-full text-[10px] uppercase tracking-[0.14em] text-muted">
                      resolve: {claim.text.slice(0, 60)}
                      {claim.text.length > 60 ? "…" : ""}
                    </span>
                    {(() => {
                      const hint = repairHints?.find((h) => h.text === claim.text);
                      if (!hint) return null;
                      return (
                        <span className="w-full text-[11px] text-muted">
                          Suggested repair: {hint.note}
                          {hint.becomes ? ` (would become ${hint.becomes})` : ""}
                        </span>
                      );
                    })()}
                    {Object.entries(CLAIM_ACTION_LABELS).map(([action, label]) => (
                      <Button
                        key={action}
                        size="sm"
                        variant="outline"
                        disabled={busy}
                        onClick={() => resolveClaim(claim.text, action)}
                      >
                        {label}
                      </Button>
                    ))}
                    {(() => {
                      const hint = repairHints?.find((h) => h.text === claim.text);
                      if (hint?.action !== "attach_evidence" || !hint.evidence_ids?.length) return null;
                      return (
                        <Button
                          size="sm"
                          disabled={busy}
                          onClick={() => resolveClaim(claim.text, "attached_evidence", hint.evidence_ids)}
                        >
                          Attach suggested source ({hint.evidence_ids.join(", ")})
                        </Button>
                      );
                    })()}
                  </div>
                ))}
              </div>
            ) : null}
          </div>
        </div>

        <div className="flex flex-col gap-3 border-t border-border pt-3">
          <span className="font-mono text-[10px] uppercase tracking-[0.16em] text-muted">
            Production
          </span>
          <div className="flex flex-wrap items-center gap-2">
            <Badge tone="accent">{detail.production_status || "idea"}</Badge>
            {(PRODUCTION_NEXT[detail.production_status] || []).map((next) => (
              <Button
                key={next}
                size="sm"
                variant="outline"
                disabled={busy}
                onClick={() =>
                  patch(
                    // The recording typed below travels with the move, so the
                    // later step to "ready to publish" finds it saved.
                    next === "recorded" && detail.recording_id
                      ? { production_status: next, recording_id: detail.recording_id }
                      : { production_status: next },
                  )
                }
              >
                {next.replace(/_/g, " ")}
              </Button>
            ))}
            {detail.production_status === "ready_to_record" ? (
              <Input
                className="max-w-xs"
                aria-label="Recording id"
                placeholder="recording id (saved when you leave the field)"
                value={detail.recording_id ?? ""}
                onChange={(e) =>
                  setDetail({ ...detail, recording_id: e.target.value || null })
                }
                onBlur={() => patch({ recording_id: detail.recording_id })}
              />
            ) : null}
          </div>
          <Textarea
            value={detail.production_notes ?? ""}
            placeholder="Production notes (shots, guests, locations, deadlines)"
            onChange={(e) =>
              setDetail({ ...detail, production_notes: e.target.value })
            }
            onBlur={() => patch({ production_notes: detail.production_notes })}
          />
          <div className="flex flex-wrap items-center gap-2">
            {Object.entries(detail.checklist || {}).map(([item, done]) => (
              <label key={item} className="flex items-center gap-1 text-xs text-muted">
                <input
                  type="checkbox"
                  checked={Boolean(done)}
                  onChange={() =>
                    patch({
                      checklist: { ...detail.checklist, [item]: !done },
                    })
                  }
                />
                {item}
              </label>
            ))}
            <Input
              className="max-w-[12rem]"
              placeholder="add checklist item"
              onKeyDown={(e) => {
                if (e.key === "Enter" && e.currentTarget.value.trim()) {
                  patch({
                    checklist: {
                      ...detail.checklist,
                      [e.currentTarget.value.trim()]: false,
                    },
                  });
                  e.currentTarget.value = "";
                }
              }}
            />
          </div>

          {detail.concept && Object.keys(detail.concept).length ? (
            <div className="flex flex-col gap-1 rounded-md bg-surface-2 p-3 ring-surface">
              <span className="font-mono text-[10px] uppercase tracking-[0.14em] text-muted">
                Production concept
              </span>
              <p className="text-xs"><strong>Problem:</strong> {detail.concept.audience_problem}</p>
              <p className="text-xs"><strong>Premise:</strong> {detail.concept.premise}</p>
              <p className="text-xs"><strong>Demonstration:</strong> {detail.concept.demonstration}</p>
              <p className="text-xs"><strong>Visible result:</strong> {detail.concept.visible_result}</p>
              <p className="text-xs"><strong>Viewer transformation:</strong> {detail.concept.viewer_transformation}</p>
              <p className="text-xs"><strong>Unique contribution:</strong> {detail.concept.unique_contribution}</p>
            </div>
          ) : null}

        <div className="flex flex-col gap-3 border-t border-border pt-3">
          <span className="font-mono text-[10px] uppercase tracking-[0.16em] text-muted">
            Production dossier
          </span>
          <p className="text-xs text-muted">
            A version-bound PDF with the script, shot list, preparation, packaging
            and fact-check status. A draft is marked until its claims are resolved.
          </p>
          <div className="flex flex-wrap gap-2">
            <a href={api.pdfUrl(detail.id)} download>
              <Button size="sm">Download production PDF</Button>
            </a>
            <Button size="sm" variant="outline" onClick={loadDossier}>
              {showDossier ? "Hide dossier" : "Preview dossier"}
            </Button>
          </div>
          {showDossier && dossier ? <DossierPreview dossier={dossier} /> : null}
        </div>

        <div className="flex flex-col gap-3 border-t border-border pt-3">
          <span className="font-mono text-[10px] uppercase tracking-[0.16em] text-muted">
            Publishing package
          </span>
          <div className="flex flex-wrap gap-2">
            <Button size="sm" variant="outline" onClick={loadPublishing}>
              {showPublishing ? "Hide publishing" : "Prepare publishing"}
            </Button>
          </div>
          {showPublishing && publishing ? (
            <div className="flex flex-col gap-3 rounded-md bg-surface-2 p-3 text-xs ring-surface">
              <div className="flex flex-wrap items-center gap-2">
                <Badge tone={publishing.ready ? "success" : "muted"}>
                  {publishing.ready ? "ready" : "not ready"}
                </Badge>
                <span className="text-muted">v{String(publishing.script_version ?? "—")} · {String(publishing.format ?? "—")}</span>
              </div>
              <p><strong>Title:</strong> {String(publishing.title || "—")}</p>
              <p><strong>Description:</strong> {String(publishing.description || "—")}</p>
              <p><strong>Thumbnail:</strong> {String(publishing.thumbnail_concept || "—")}</p>
              <p><strong>Requirements:</strong> {String((publishing.requirements as Record<string, unknown>)?.aspect || "")} · {(publishing.publication_checklist as string[])?.join(" · ")}</p>
              {(publishing.fact_status as Record<string, unknown>)?.outcome_pending ? (
                <p className="text-danger">Outcome pending — record the real result before publishing.</p>
              ) : null}
              <div className="flex flex-wrap items-center gap-2 border-t border-border pt-2">
                <Select aria-label="Publishing platform" value={pubPlatform} onChange={(e) => setPubPlatform(e.target.value)}>
                  {["youtube_long", "youtube_shorts", "youtube_live", "tiktok", "instagram_reels"].map((p) => (
                    <option key={p} value={p}>{p}</option>
                  ))}
                </Select>
                <Input
                  className="max-w-sm"
                  placeholder="https://… (published URL)"
                  value={pubUrl}
                  onChange={(e) => setPubUrl(e.target.value)}
                />
                <Button size="sm" variant="outline" disabled={busy} onClick={recordPublication}>
                  Record publication
                </Button>
              </div>
              <p className="text-muted">
                Recording a publication is manual and honest; Clipdesk never publishes for you.
              </p>
            </div>
          ) : null}
        </div>

        {canAssign ? (
          <div className="flex flex-col gap-3 border-t border-border pt-3">
            <span className="font-mono text-[10px] uppercase tracking-[0.16em] text-muted">
              Assign production
            </span>
            <div className="flex flex-wrap items-center gap-2">
              <Select aria-label="Assignee" value={assignee} onChange={(e) => setAssignee(e.target.value)}>
                <option value="">Choose a creator or editor…</option>
                {team.map((member) => (
                  <option key={member.id} value={member.id}>
                    {member.display_name || member.email || member.id}
                  </option>
                ))}
              </Select>
              <Input
                type="date"
                aria-label="Due date"
                value={dueDate}
                onChange={(e) => setDueDate(e.target.value)}
                className="max-w-[10rem]"
              />
              <Select aria-label="Priority" value={priority} onChange={(e) => setPriority(e.target.value)}>
                <option value="low">low</option>
                <option value="medium">medium</option>
                <option value="high">high</option>
              </Select>
              <Button size="sm" disabled={busy || detail.status !== "approved"} onClick={assign}>
                Assign
              </Button>
            </div>
            {detail.status !== "approved" ? (
              <p className="text-xs text-muted">
                Approve the opportunity before assigning it.
              </p>
            ) : null}
            {detail.assignee_id ? (
              <p className="text-xs text-muted">
                Assigned to {detail.assignee_id} · priority {detail.priority}
                {detail.due_date ? ` · due ${String(detail.due_date).slice(0, 10)}` : ""}
              </p>
            ) : null}
          </div>
        ) : null}
          <div className="grid gap-2 sm:grid-cols-2">
            {["youtube_long", "youtube_shorts", "tiktok", "instagram_reels"].map(
              (platform) => {
                const draft = detail.platform_drafts?.[platform] || {};
                return (
                  <div key={platform} className="rounded-md bg-surface-2 p-2 ring-surface">
                    <span className="font-mono text-[10px] uppercase tracking-[0.14em] text-muted">
                      {platform}
                    </span>
                    <Input
                      className="mt-1"
                      placeholder="title"
                      value={draft.title ?? ""}
                      onChange={(e) =>
                        setDetail({
                          ...detail,
                          platform_drafts: {
                            ...detail.platform_drafts,
                            [platform]: { ...draft, title: e.target.value },
                          },
                        })
                      }
                      onBlur={() => patch({ platform_drafts: detail.platform_drafts })}
                    />
                    <Textarea
                      className="mt-1"
                      placeholder="description"
                      value={draft.description ?? ""}
                      onChange={(e) =>
                        setDetail({
                          ...detail,
                          platform_drafts: {
                            ...detail.platform_drafts,
                            [platform]: { ...draft, description: e.target.value },
                          },
                        })
                      }
                      onBlur={() => patch({ platform_drafts: detail.platform_drafts })}
                    />
                  </div>
                );
              },
            )}
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2 border-t border-border pt-3">
          {detail.claims.length === 0 && detail.status !== "approved" ? (
            <div className="flex flex-wrap items-center gap-2">
              <Select
                aria-label="Claim-free format"
                value={claimFreeReason}
                onChange={(e) => setClaimFreeReason(e.target.value)}
              >
                <option value="">Claim-free format…</option>
                <option value="personal_story">Personal story</option>
                <option value="comedy_sketch">Comedy sketch</option>
                <option value="opinion">Opinion piece</option>
                <option value="creative_demo">Creative demonstration</option>
                <option value="other">Other</option>
              </Select>
              <Button
                size="sm"
                disabled={busy || !claimFreeReason}
                onClick={() =>
                  patch({ claim_free_reason: claimFreeReason, status: "approved" })
                }
              >
                Approve as claim-free
              </Button>
            </div>
          ) : null}
          {detail.status !== "rejected" ? (
            <div className="flex flex-wrap items-center gap-2">
              <Select aria-label="Rejection reason"
                value={rejectReason}
                onChange={(e) => setRejectReason(e.target.value)}
              >
                <option value="">Rejection reason…</option>
                {Object.entries(REJECTION_REASONS).map(([value, label]) => (
                  <option key={value} value={value}>
                    {label}
                  </option>
                ))}
              </Select>
              <Button
                size="sm"
                variant="outline"
                disabled={busy || !rejectReason}
                onClick={async () => {
                  const out = await api.rejectIdea(detail.id, rejectReason);
                  setDetail(out.idea);
                  onChanged();
                  toast("Feedback recorded", "success");
                }}
              >
                Reject with reason
              </Button>
            </div>
          ) : null}
          <div className="ml-auto flex flex-wrap gap-2">
            {detail.status !== "approved" ? (
              <Button
                size="sm"
                disabled={busy || !!detail.blocking_claims?.length}
                title={detail.blocking_claims?.length ? "Correct the blocking claims first" : undefined}
                onClick={() => setStatus("approved")}
              >
                Approve for production
              </Button>
            ) : null}
            {detail.status !== "rejected" ? (
              <Button size="sm" variant="outline" disabled={busy} onClick={() => setStatus("rejected")}>
                Reject
              </Button>
            ) : null}
            {detail.status !== "archived" ? (
              <Button size="sm" variant="outline" disabled={busy} onClick={() => setStatus("archived")}>
                Archive
              </Button>
            ) : (
              <Button size="sm" variant="outline" disabled={busy} onClick={() => setStatus("candidate")}>
                Restore
              </Button>
            )}
            <Button
              size="sm"
              variant="outline"
              disabled={busy}
              onClick={async () => {
                setBusy(true);
                try {
                  setDetail(await api.regenerateIdea(detail.id));
                  onChanged();
                  toast("Writing a new version on your computer — refresh in a few minutes", "success");
                } catch (e) {
                  setNotice(e instanceof Error ? e.message : "Regeneration unavailable");
                } finally {
                  setBusy(false);
                }
              }}
            >
              {(detail.script?.narrative?.length ?? 0) > 0 ? "Rebuild idea" : "Complete script"}
            </Button>
            <Button
              size="sm"
              variant="outline"
              disabled={busy}
              onClick={async () => {
                setBusy(true);
                try {
                  const res = await api.reviewIdea(detail.id);
                  setDetail({ ...detail, editorial_review: res.editorial_review });
                  toast("Editorial review saved", "success");
                } catch (e) {
                  setNotice(e instanceof Error ? e.message : "Review unavailable");
                } finally {
                  setBusy(false);
                }
              }}
            >
              Editorial review
            </Button>
          </div>
        </div>
      </div>
    </IdeaFrame>
  );
}

function IdeaFrame({
  inline,
  hideTitle = false,
  title,
  onClose,
  children,
}: {
  inline: boolean;
  hideTitle?: boolean;
  title: string;
  onClose: () => void;
  children: React.ReactNode;
}) {
  if (!inline) {
    return (
      <Dialog open onClose={onClose} title={title}>
        {children}
      </Dialog>
    );
  }
  return (
    <article className="flex min-w-0 flex-col gap-4">
      {hideTitle ? null : <h1 className="app-h1 text-balance">{title}</h1>}
      {children}
    </article>
  );
}

export function Create({ initialChannel = "", initialIdea = "" }: {
  initialChannel?: string;
  initialIdea?: string;
}) {
  const [overview, setOverview] = useState<CreatorOverview | null>(null);
  const [topics, setTopics] = useState<Topic[]>([]);
  const [topicId, setTopicId] = useState("");
  const [channelId, setChannelId] = useState(initialChannel);
  const [researchMode, setResearchMode] = useState("daily");
  const [run, setRun] = useState<Run | null>(null);
  const [openIdea, setOpenIdea] = useState<VideoIdea | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const toast = useToast();
  const [myWork, setMyWork] = useState<VideoIdea[] | null>(null);
  // Progressive delivery: a script saved mid-run must appear without waiting
  // for the whole brief to finish.
  const deliveredScripts = useRef(0);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const [ov, tp, work] = await Promise.all([
        api.creatorOverview(),
        api.enabledTopics(),
        api.myWork().catch(() => ({ items: [] })),
      ]);
      setOverview(ov);
      setTopics(tp.items);
      setMyWork(work.items);
      // Default the brief to the selected channel's own latest research, so the
      // context is channel-scoped rather than the alphabetically first topic.
      const channelRun = channelId
        ? ov.topics.find((t) => t.latest_run.channel_id === channelId)
        : undefined;
      if (!topicId && channelRun?.topic_id) {
        setTopicId(channelRun.topic_id);
      } else if (!topicId && tp.items.length) {
        setTopicId(tp.items[0].id);
      }
      const running = ov.topics.find(
        (t) => t.latest_run.status === "running"
          && (!channelId || t.latest_run.channel_id === channelId),
      );
      if (running) {
        setTopicId(running.topic_id ?? topicId);
        setRun({
          ...running.latest_run,
          counters: running.latest_run.counters ?? {},
          checkpoints: running.latest_run.checkpoints ?? [],
          job_id: running.latest_run.job_id ?? null,
          cancel_requested: false,
        } as Run);
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not load the workspace");
    } finally {
      setLoading(false);
    }
  }, [topicId]);

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // A deep link from Channels or Opportunities opens the idea directly.
  useEffect(() => {
    if (!initialIdea) return;
    api.idea(initialIdea).then(setOpenIdea).catch(() => {});
  }, [initialIdea]);

  useEffect(() => {
    if (!run || run.status !== "running") return;
    const timer = setInterval(async () => {
      try {
        const fresh = (await api.topicRun(run.id)) as Run;
        setRun(fresh);
        if (fresh.status !== "running") {
          clearInterval(timer);
          setNotice(
            fresh.status === "done"
              ? "Research complete. Ranked opportunities are ready."
              : `Research ${fresh.status}${fresh.error ? `: ${fresh.error}` : ""}.`,
          );
          deliveredScripts.current = 0;
          await load();
        } else {
          const saved = Number(fresh.counters?.scripts ?? 0);
          if (saved !== deliveredScripts.current) {
            deliveredScripts.current = saved;
            load();
          }
        }
      } catch {
        /* keep polling; the next tick retries */
      }
    }, 4000);
    return () => clearInterval(timer);
  }, [run?.id, run?.status, load]);

  const ideas = useMemo(() => {
    const pool = overview?.top_opportunities ?? [];
    // While a topic is selected, show that topic's opportunities first; fall
    // back to the shared pool only when it has none yet.
    const forTopic = topicId ? pool.filter((i) => i.topic_id === topicId) : pool;
    const use = forTopic.length ? forTopic : pool;
    return [...use].sort(
      (a, b) => (b.editorial?.score ?? 0) - (a.editorial?.score ?? 0),
    );
  }, [overview, topicId]);
  const top = ideas[0];
  const rest = ideas.slice(1);

  async function researchNow(force = false) {
    if (!topicId) return;
    setBusy(true);
    setNotice(null);
    try {
      const started = await api.runTopicResearch(topicId, channelId, researchMode, force);
      const fresh = (await api.topicRun(started.run_id)) as Run;
      setRun(fresh);
      toast(force ? "New run started" : "Research started", "success");
    } catch (e) {
      setNotice(e instanceof Error ? e.message : "Could not start research");
    } finally {
      setBusy(false);
    }
  }

  async function deepenIdea(idea: VideoIdea) {
    setBusy(true);
    setNotice(null);
    try {
      const res = await api.deepenIdea(idea.id);
      if (res.revised && res.idea) setOpenIdea(res.idea);
      await load();
      toast(
        res.revised
          ? `Deep research added ${res.added} source(s) — new version v${res.version}`
          : (res.reason ?? "No new evidence changed the recommendation"),
        res.revised ? "success" : "info",
      );
    } catch (e) {
      setNotice(e instanceof Error ? e.message : "Could not deepen this opportunity");
    } finally {
      setBusy(false);
    }
  }

  async function cancelRun() {
    if (!run) return;
    try {
      await api.cancelResearchRun(run.id);
      setRun({ ...run, cancel_requested: true });
      toast("Cancellation requested", "info");
    } catch (e) {
      toast(e instanceof Error ? e.message : "Cancel failed", "danger");
    }
  }

  async function resumeRun() {
    if (!run) return;
    setBusy(true);
    try {
      const resumed = await api.resumeResearchRun(run.id);
      setRun({ ...run, id: resumed.run_id, status: "running", checkpoints: run.checkpoints });
      toast("Resuming from the last checkpoint", "success");
    } catch (e) {
      toast(e instanceof Error ? e.message : "Resume failed", "danger");
    } finally {
      setBusy(false);
    }
  }

  function openIdeaById(idea: VideoIdea) {
    setOpenIdea(idea);
  }

  const completedStages = run?.checkpoints?.filter((key) =>
    STAGE_ORDER.includes(key),
  ).length;

  return (
    <div className="flex flex-col gap-8">
      <WorkHeader
        eyebrow={`Create · ${overview?.date ?? ""}`}
        title="What is worth creating today?"
        status={
          run?.status === "running"
            ? "running"
            : ideas.length
              ? "needs"
              : "idle"
        }
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <Select
              value={topicId}
              onChange={(e) => setTopicId(e.target.value)}
              aria-label="Research topic"
            >
              {topics.map((topic) => (
                <option key={topic.id} value={topic.id}>
                  {topic.name}
                </option>
              ))}
            </Select>
            <Select
              value={channelId}
              onChange={(e) => {
                setChannelId(e.target.value);
                const match = overview?.topics.find(
                  (t) => t.latest_run.channel_id === e.target.value,
                );
                if (match?.topic_id) setTopicId(match.topic_id);
              }}
              aria-label="Research channel"
            >
              <option value="">All channels</option>
              {(overview?.channels ?? []).map((channel) => (
                <option key={channel.id} value={channel.id}>
                  {channel.display_name ?? channel.handle ?? channel.platform}
                </option>
              ))}
            </Select>
            <Select
              value={researchMode}
              onChange={(e) => setResearchMode(e.target.value)}
              aria-label="Research mode"
            >
              <option value="quick">Quick — ideas only</option>
              <option value="standard">Standard — research + original concepts</option>
              <option value="complete">Complete — research, concepts and scripts</option>
              <option value="deep">Deep — wider research</option>
              <option value="autonomous">Autonomous — recurring edition</option>
            </Select>
            <Button onClick={() => researchNow(false)} disabled={busy || !topicId || run?.status === "running"}>
              Research now
            </Button>
            {run?.status !== "running" ? (
              <Button variant="outline" onClick={() => researchNow(true)} disabled={busy || !topicId}>
                New run
              </Button>
            ) : null}
          </div>
        }
      />

      <PageState loading={loading} error={error}>
        {notice ? <Notice tone="info">{notice}</Notice> : null}

        {myWork && myWork.length ? (
          <Section title="Assigned to me" count={myWork.length}>
            <Card className="flex flex-col gap-3">
              {myWork.map((idea) => (
                <div key={idea.id} className="flex flex-col gap-1 border-b border-border py-2 last:border-0">
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div className="min-w-0">
                      <Link href={`/research/ideas/${idea.id}`} className="text-sm font-medium leading-snug hover:text-accent">
                        {idea.title}
                      </Link>
                      <p className="text-xs text-muted">
                        {idea.production_status?.replace(/_/g, " ") || "assigned"}
                        {idea.priority ? ` · ${idea.priority}` : ""}
                        {idea.due_date ? ` · due ${String(idea.due_date).slice(0, 10)}` : ""}
                      </p>
                    </div>
                    <div className="flex shrink-0 items-center gap-2">
                      <a href={api.pdfUrl(idea.id)} download>
                        <Button size="sm" variant="outline">Production PDF</Button>
                      </a>
                      <Link href={`/research/ideas/${idea.id}`}>
                        <Button size="sm">Open</Button>
                      </Link>
                    </div>
                  </div>
                  <p className="text-xs text-muted">{idea.promise}</p>
                </div>
              ))}
            </Card>
          </Section>
        ) : null}

        {run && ["running", "failed", "interrupted", "cancelled", "partially_completed", "budget_exhausted"].includes(run.status) ? (
          <Card className="flex flex-col gap-4">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div className="flex flex-col gap-1">
                <div className="flex items-center gap-2">
                  {run.status === "running" ? <LiveDot tone="accent" label="research running" /> : null}
                  <h2 className="app-h3">
                    {run.status === "running"
                      ? `Researching: ${run.stage ?? "starting"}`
                      : `Last run ${run.status}`}
                  </h2>
                </div>
                <p className="text-sm text-muted">{run.detail}</p>
                {run.error ? <p className="text-xs text-danger">{run.error}</p> : null}
              </div>
              <div className="flex gap-2">
                {run.status === "running" ? (
                  <Button size="sm" variant="outline" onClick={cancelRun}>
                    Cancel
                  </Button>
                ) : (
                  <Button size="sm" onClick={resumeRun} disabled={busy || !run.checkpoints.length}>
                    Resume from checkpoint
                  </Button>
                )}
              </div>
            </div>
            {run.status === "running" ? (
              <div className="flex flex-wrap items-center gap-2" data-testid="research-progress">
                {STAGE_ORDER.map((stage) => {
                  const done = run.checkpoints?.includes(stage);
                  const active = run.stage === stage;
                  return (
                    <span
                      key={stage}
                      className={`rounded-sm px-2 py-1 font-mono text-[10px] uppercase tracking-[0.14em] ${
                        done
                          ? "bg-success-soft text-success"
                          : active
                            ? "bg-accent-soft text-accent"
                            : "bg-surface-2 text-muted"
                      }`}
                    >
                      {stage}
                    </span>
                  );
                })}
                <span className="ml-auto font-mono text-xs text-muted">
                  {completedStages ?? 0}/{STAGE_ORDER.length} stages
                </span>
              </div>
            ) : null}
            {run.status === "running" ? (
              <p className="text-xs text-muted">
                Opportunities appear below as each script is validated; the brief
                finishes when every ranked idea has a script.
              </p>
            ) : null}
            <div className="flex flex-wrap gap-2">
              {[
                ["requests", run.counters.requests],
                ["evidence", run.counters.evidence],
                ["providers", run.counters.providers ? Object.keys(run.counters.providers).length : 0],
                ["demand", run.counters.demand_observed],
                ["gap rounds", run.counters.gap_rounds],
                ["clusters", run.counters.clusters],
                ["candidates", run.counters.candidates],
                ["qualified", run.counters.qualified],
                ["rejected", run.counters.rejected_gates],
                ["scripts", run.counters.scripts],
                ["flagged claims", run.counters.flagged_claims],
              ].map(([label, value]) => (
                <span key={String(label)} className="rounded-sm bg-surface-2 px-2 py-1 font-mono text-[10px] text-muted">
                  {label} {value ?? 0}
                </span>
              ))}
            </div>
            {(run as { mode?: string }).mode &&
            (run as { mode?: string }).mode !== "daily" ? (
              <Badge tone="accent">
                {(run as { mode?: string }).mode} mode
              </Badge>
            ) : null}
            {run.status === "done" &&
            ((run as { result?: { candidates?: unknown[] } }).result?.candidates
              ?.length ?? 0) > 0 &&
            !run.counters?.scripts ? (
              <div className="flex flex-col gap-1">
                <span className="font-mono text-[10px] uppercase tracking-[0.16em] text-muted">
                  Quick angles
                </span>
                <ul className="flex flex-col gap-1 text-sm">
                  {(
                    (run as {
                      result?: { candidates?: Array<{ title: string; angle: string }> };
                    }).result?.candidates ?? []
                  ).slice(0, 5).map((candidate, i) => (
                    <li key={i}>
                      <span className="font-medium">{candidate.title}</span>
                      <span className="text-muted"> — {candidate.angle}</span>
                    </li>
                  ))}
                </ul>
              </div>
            ) : null}
          </Card>
        ) : null}

        {top ? (
          <section className="flex flex-col gap-3">
            <div className="flex items-center gap-2">
              <Eyebrow>Highest-ranked opportunity</Eyebrow>
              <Badge tone="accent">
                {top.editorial?.verdict ?? "unrated"} · {top.editorial?.score?.toFixed(0) ?? "—"}/100
              </Badge>
            </div>
            <Card className="flex flex-col gap-4 ring-1 ring-accent/30">
              <div className="flex flex-col gap-2">
                <h3 className="text-xl font-semibold leading-tight">{top.title}</h3>
                <p className="text-sm text-muted">{top.angle}</p>
                <p className="text-sm">{top.why_now}</p>
              </div>
              {top.qualification ? (
                <div className="flex flex-wrap items-center gap-2 text-xs">
                  <Badge tone="accent">
                    {top.qualification.classification?.replace(/_/g, " ").toLowerCase()}
                  </Badge>
                  <span className="text-muted">
                    demand {top.qualification.demand?.observed ?? 0} observed ·{" "}
                    {top.qualification.demand?.indirect ?? 0} indirect
                  </span>
                  {top.qualification.gates?.length ? (
                    <span className="text-danger">
                      gates: {top.qualification.gates.join(", ")}
                    </span>
                  ) : (
                    <span className="text-success">no hard gates</span>
                  )}
                  {top.qualification.deferred_reasons?.length ? (
                    <span className="text-muted">
                      deferred: {top.qualification.deferred_reasons.join(", ")}
                    </span>
                  ) : null}
                </div>
              ) : null}
              {top.angles?.length ? (
                <div className="flex flex-col gap-1">
                  <span className="font-mono text-[10px] uppercase tracking-[0.16em] text-muted">
                    Competing angles
                  </span>
                  <ul className="flex flex-col gap-1 text-sm">
                    {top.angles.map((angle, i) => (
                      <li key={i}>
                        <span className="text-xs text-muted">{angle.approach}:</span>{" "}
                        {angle.angle}
                      </li>
                    ))}
                  </ul>
                </div>
              ) : null}
              {top.gaps?.length ? (
                <div className="flex flex-col gap-1">
                  <span className="font-mono text-[10px] uppercase tracking-[0.16em] text-muted">
                    Evidence gaps investigated
                  </span>
                  <ul className="flex flex-col gap-1 text-sm">
                    {top.gaps.flatMap((round) => round.gaps).slice(0, 6).map((gap, i) => (
                      <li key={i}>
                        <span className="text-xs text-muted">{gap.purpose}:</span>{" "}
                        {gap.query}
                        <span className="text-xs text-muted"> (+{gap.added})</span>
                      </li>
                    ))}
                  </ul>
                </div>
              ) : null}
              <div className="grid gap-4 sm:grid-cols-3">
                <div>
                  <span className="font-mono text-[10px] uppercase tracking-[0.16em] text-muted">
                    Why watch
                  </span>
                  <p className="mt-1 text-sm">{top.promise}</p>
                </div>
                <div>
                  <span className="font-mono text-[10px] uppercase tracking-[0.16em] text-muted">
                    Evidence coverage
                  </span>
                  <p className="mt-1 text-sm">
                    {top.sources.length} cited source(s) ·{" "}
                    {Math.round((top.editorial?.coverage ?? 0) * 100)}% evidenced
                  </p>
                  <ul className="mt-2 flex flex-col gap-1">
                    {top.sources.slice(0, 4).map((source) => (
                      <li key={source} className="truncate text-xs">
                        <a href={source} target="_blank" rel="noreferrer" className="text-accent hover:underline">
                          {source}
                        </a>
                      </li>
                    ))}
                  </ul>
                </div>
                <div>
                  <span className="font-mono text-[10px] uppercase tracking-[0.16em] text-muted">
                    Claims
                  </span>
                  <div className="mt-1 flex flex-wrap gap-1">
                    {top.claims.slice(0, 4).map((claim, i) => (
                      <Badge key={i} tone={claimTone(claim.status)}>
                        {claim.status ?? "unchecked"}
                      </Badge>
                    ))}
                    {!top.claims.length ? <span className="text-xs text-muted">none asserted</span> : null}
                  </div>
                </div>
              </div>
              <div className="flex flex-wrap gap-2 border-t border-border pt-3">
                <Button size="sm" onClick={() => openIdeaById(top)}>
                  Open the idea
                </Button>
                {top.status !== "approved" ? (
                  <Button
                    size="sm"
                    variant="outline"
                    onClick={async () => {
                      try {
                        await api.updateIdea(top.id, { status: "approved" });
                        await load();
                        toast("Approved for production", "success");
                      } catch (e) {
                        toast(e instanceof Error ? e.message : "Approval blocked", "danger");
                      }
                    }}
                  >
                    Approve
                  </Button>
                ) : null}
              </div>
            </Card>
          </section>
        ) : (
          <Card>
            <p className="text-sm text-muted">
              No qualified opportunities yet. Choose a topic and run research to get the first
              ranked brief.
            </p>
          </Card>
        )}

        <div className="grid gap-8 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
          <Section title="Other opportunities" count={rest.length}>
            <div className="grid gap-3 sm:grid-cols-2">
              {rest.map((idea) => (
                <Card key={idea.id} className="flex flex-col gap-2">
                  <div className="flex items-start justify-between gap-2">
                    <h3 className="text-sm font-semibold leading-snug">{idea.title}</h3>
                    <Badge tone={idea.editorial?.verdict === "PROMISING" ? "success" : "muted"}>
                      {idea.editorial?.score?.toFixed(0) ?? "—"}
                    </Badge>
                  </div>
                  <p className="text-xs text-muted">{idea.angle}</p>
                  <div className="mt-auto flex gap-2 pt-2">
                    <Button size="sm" variant="outline" onClick={() => openIdeaById(idea)}>
                      Open
                    </Button>
                  </div>
                </Card>
              ))}
            </div>
          </Section>

          <div className="flex flex-col gap-8">
            <Section title="Emerging subjects" count={overview?.emerging.length}>
              <Card>
                {overview?.emerging.length ? (
                  <ul className="flex flex-col gap-2">
                    {overview.emerging.map((cluster, i) => (
                      <li key={i} className="flex items-center justify-between gap-2 text-sm">
                        <span className="truncate">{cluster.title}</span>
                        <span className="font-mono text-[10px] text-muted">
                          {cluster.members} records
                        </span>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="text-sm text-muted">Not enough comparable evidence yet.</p>
                )}
              </Card>
            </Section>
            <Section title="Production queue" count={overview?.production_queue.length}>
              <Card>
                {overview?.production_queue.length ? (
                  <ul className="flex flex-col gap-2">
                    {overview.production_queue.map((idea) => (
                      <li key={idea.id}>
                        <button
                          className="w-full text-left text-sm text-accent hover:underline"
                          onClick={() => openIdeaById(idea)}
                        >
                          {idea.title}
                        </button>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="text-sm text-muted">Approve an idea to add it here.</p>
                )}
              </Card>
            </Section>
          </div>
        </div>
      </PageState>

      <CreatorProfile />

      {openIdea ? (
        <IdeaDialog
          key={`${openIdea.id}:${openIdea.current_version}`}
          idea={openIdea}
          onClose={() => setOpenIdea(null)}
          onChanged={() => load()}
          onDeepen={deepenIdea}
        />
      ) : null}
    </div>
  );
}
