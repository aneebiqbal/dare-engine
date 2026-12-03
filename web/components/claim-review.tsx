"use client";

/**
 * Claim-level review of an idea's current script.
 *
 * One row per factual sentence: the exact sentence, the normalised claim, the
 * source that supports or contradicts it with the excerpt, a status, why, and
 * a suggested correction. Questions, opinions, promises, instructions and
 * planned tests are not claims and are only counted. A row can be corrected
 * (that one sentence is replaced in the script, a new version is stored and
 * only that claim is checked again) or simply rechecked.
 *
 * Props (for page owners mounting it):
 *   ideaId     the video idea id (required)
 *   onChanged  called after a correction stored a new script version, so the
 *              page can reload the script shown elsewhere (optional)
 *   readOnly   hide the correct/recheck actions, e.g. for a viewer (optional)
 *
 * API: GET /ideas/{id}/claims, POST /ideas/{id}/claims/{claimId}/revalidate
 * with {text?: string, evidence_ids?: string[]}.
 */

import { useCallback, useEffect, useMemo, useState } from "react";
import { ApiError } from "@/lib/api";
import { Badge, Button, Card, Notice } from "./ui";

export type ClaimStatus =
  | "SUPPORTED"
  | "PARTIALLY_SUPPORTED"
  | "DISPUTED"
  | "UNSUPPORTED"
  | "CREATOR_VERIFICATION_REQUIRED"
  | "NOT_YET_CHECKED";

export type ReviewedClaim = {
  id?: string;
  text: string;
  sentence?: string;
  normalized?: string;
  kind?: string;
  location?: string;
  status: ClaimStatus | string;
  explanation?: string;
  reason?: string;
  correction?: string;
  excerpt?: string;
  source?: {
    id?: string;
    title?: string;
    url?: string | null;
    authority?: string;
    published_at?: string | null;
    relation?: "supports" | "contradicts";
  } | null;
  script_version?: number;
};

export type ClaimReviewResponse = {
  idea_id: string;
  current_version: number;
  review_version: string | null;
  claims: ReviewedClaim[];
  summary: Record<string, number>;
  excluded: Record<string, number>;
  blocking: number;
  readiness: string;
};

type RevalidateResponse = {
  claim: ReviewedClaim;
  removed: boolean;
  readiness: string;
  blocking: number;
  current_version: number;
};

const STATUS_LABEL: Record<string, string> = {
  SUPPORTED: "Supported",
  PARTIALLY_SUPPORTED: "Partly supported",
  DISPUTED: "Disputed",
  UNSUPPORTED: "Unsupported",
  CREATOR_VERIFICATION_REQUIRED: "You verify",
  NOT_YET_CHECKED: "Not checked yet",
};

const STATUS_TONE: Record<string, "success" | "danger" | "accent" | "needs" | "muted"> = {
  SUPPORTED: "success",
  PARTIALLY_SUPPORTED: "needs",
  DISPUTED: "danger",
  UNSUPPORTED: "danger",
  CREATOR_VERIFICATION_REQUIRED: "accent",
  NOT_YET_CHECKED: "muted",
};

const KIND_LABEL: Record<string, string> = {
  question: "questions",
  opinion: "opinions",
  creative_direction: "promises and directions",
  proposed_experiment: "planned tests",
  framing: "general framing",
};

type Filter = "all" | "blocking" | "check" | "supported";
const BLOCKING = new Set(["UNSUPPORTED", "DISPUTED"]);

function csrf(): string {
  if (typeof document === "undefined") return "";
  const m = document.cookie.match(/(?:^|;\s*)clipdesk_csrf=([^;]+)/);
  return m ? decodeURIComponent(m[1]) : "";
}

async function call<T>(method: string, path: string, body?: unknown): Promise<T> {
  const headers: Record<string, string> = {};
  if (body !== undefined) headers["Content-Type"] = "application/json";
  const token = csrf();
  if (token) headers["X-CSRF-Token"] = token;
  const res = await fetch(`/api${path}`, {
    method,
    headers,
    body: body !== undefined ? JSON.stringify(body) : undefined,
    cache: "no-store",
  });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const data = await res.json();
      const raw = data?.error?.message ?? data?.detail ?? data;
      detail = typeof raw === "string" ? raw : JSON.stringify(raw);
    } catch {
      /* keep statusText */
    }
    throw new ApiError(res.status, detail);
  }
  return (await res.json()) as T;
}

export const claimReviewApi = {
  get: (ideaId: string) => call<ClaimReviewResponse>("GET", `/ideas/${ideaId}/claims`),
  revalidate: (ideaId: string, claimId: string, body: { text?: string; evidence_ids?: string[] } = {}) =>
    call<RevalidateResponse>("POST", `/ideas/${ideaId}/claims/${claimId}/revalidate`, body),
};

function where(location?: string): string {
  if (!location) return "";
  if (location.startsWith("beat:")) return `Beat ${Number(location.slice(5)) + 1}`;
  return location.replace("_", " ");
}

function ClaimRow({
  claim,
  readOnly,
  busy,
  onRecheck,
  onCorrect,
}: {
  claim: ReviewedClaim;
  readOnly: boolean;
  busy: boolean;
  onRecheck: () => void;
  onCorrect: (text: string) => void;
}) {
  const sentence = claim.sentence ?? claim.text;
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(sentence);
  const explanation = claim.explanation ?? claim.reason;
  const blocking = BLOCKING.has(claim.status);
  return (
    <li className={`flex flex-col gap-2 rounded-md border p-3 ${blocking ? "border-danger/50" : "border-border"}`}>
      <div className="flex flex-wrap items-center gap-2">
        <Badge tone={STATUS_TONE[claim.status] ?? "muted"}>{STATUS_LABEL[claim.status] ?? claim.status}</Badge>
        {claim.location ? <span className="text-xs text-muted">{where(claim.location)}</span> : null}
        {claim.kind && claim.kind !== "factual" ? (
          <span className="text-xs text-muted">{claim.kind.replace("_", " ")}</span>
        ) : null}
      </div>
      <blockquote className="border-l-2 border-border pl-3 text-sm">“{sentence}”</blockquote>
      {claim.normalized && claim.normalized !== sentence ? (
        <p className="text-xs text-muted">
          <span className="font-medium text-text">Claim:</span> {claim.normalized}
        </p>
      ) : null}
      {explanation ? <p className="text-xs">{explanation}</p> : null}
      {claim.source ? (
        <div className="rounded-md bg-surface-2 p-2 text-xs">
          <p>
            <span className="font-medium">
              {claim.source.relation === "contradicts" ? "Contradicted by" : "Source"}:
            </span>{" "}
            {claim.source.url ? (
              <a href={claim.source.url} target="_blank" rel="noreferrer" className="underline">
                {claim.source.title || claim.source.url}
              </a>
            ) : (
              claim.source.title
            )}
            {claim.source.authority ? <span className="text-muted"> · {claim.source.authority}</span> : null}
            {claim.source.published_at ? (
              <span className="text-muted"> · {String(claim.source.published_at).slice(0, 10)}</span>
            ) : null}
          </p>
          {claim.excerpt ? <p className="mt-1 text-muted">“{claim.excerpt}”</p> : null}
        </div>
      ) : null}
      {claim.correction ? (
        <p className="text-xs">
          <span className="font-medium">Suggested correction:</span> {claim.correction}
        </p>
      ) : null}
      {!readOnly ? (
        editing ? (
          <div className="flex flex-col gap-2">
            <label className="text-xs font-medium" htmlFor={`claim-${claim.id}`}>
              Corrected sentence (only this sentence changes in the script)
            </label>
            <textarea
              id={`claim-${claim.id}`}
              className="min-h-20 rounded-md border border-border bg-surface p-2 text-sm"
              value={draft}
              maxLength={600}
              onChange={(e) => setDraft(e.target.value)}
            />
            <div className="flex gap-2">
              <Button
                size="sm"
                disabled={busy || !draft.trim() || draft.trim() === sentence}
                onClick={() => {
                  onCorrect(draft.trim());
                  setEditing(false);
                }}
              >
                Save and recheck
              </Button>
              <Button size="sm" variant="ghost" onClick={() => setEditing(false)}>
                Cancel
              </Button>
            </div>
          </div>
        ) : (
          <div className="flex gap-2">
            <Button size="sm" variant="outline" disabled={busy || !claim.id} onClick={() => setEditing(true)}>
              Correct
            </Button>
            <Button size="sm" variant="ghost" disabled={busy || !claim.id} onClick={onRecheck}>
              {busy ? "Checking…" : "Recheck"}
            </Button>
          </div>
        )
      ) : null}
    </li>
  );
}

export function ClaimReview({
  ideaId,
  onChanged,
  readOnly = false,
}: {
  ideaId: string;
  onChanged?: () => void;
  readOnly?: boolean;
}) {
  const [data, setData] = useState<ClaimReviewResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [filter, setFilter] = useState<Filter>("all");
  const [busy, setBusy] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setData(await claimReviewApi.get(ideaId));
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not load the claim review");
    }
  }, [ideaId]);

  useEffect(() => {
    void load();
  }, [load]);

  const act = useCallback(
    async (claim: ReviewedClaim, text?: string) => {
      if (!claim.id) return;
      setBusy(claim.id);
      try {
        await claimReviewApi.revalidate(ideaId, claim.id, text ? { text } : {});
        await load();
        if (text) onChanged?.();
      } catch (e) {
        setError(e instanceof Error ? e.message : "Could not recheck this claim");
      } finally {
        setBusy(null);
      }
    },
    [ideaId, load, onChanged],
  );

  const shown = useMemo(() => {
    const claims = data?.claims ?? [];
    if (filter === "blocking") return claims.filter((c) => BLOCKING.has(c.status));
    if (filter === "check")
      return claims.filter((c) => ["PARTIALLY_SUPPORTED", "CREATOR_VERIFICATION_REQUIRED", "NOT_YET_CHECKED"].includes(c.status));
    if (filter === "supported") return claims.filter((c) => c.status === "SUPPORTED");
    return claims;
  }, [data, filter]);

  const excluded = Object.entries(data?.excluded ?? {}).filter(([, n]) => n > 0);

  return (
    <Card as="section">
      <div className="flex flex-col gap-3" aria-labelledby={`claims-${ideaId}`} role="region">
      <div className="flex flex-wrap items-center gap-2">
        <h3 id={`claims-${ideaId}`} className="text-sm font-semibold">
          Fact check
        </h3>
        {data ? (
          <Badge tone={data.blocking ? "danger" : "success"}>
            {data.blocking ? `${data.blocking} blocking` : "nothing blocking"}
          </Badge>
        ) : null}
        <div className="ml-auto flex flex-wrap gap-1" role="group" aria-label="Filter claims">
          {(["all", "blocking", "check", "supported"] as Filter[]).map((f) => (
            <Button
              key={f}
              size="sm"
              variant={filter === f ? "primary" : "ghost"}
              aria-pressed={filter === f}
              onClick={() => setFilter(f)}
            >
              {f === "all" ? "All" : f === "blocking" ? "Blocking" : f === "check" ? "To check" : "Supported"}
            </Button>
          ))}
        </div>
      </div>
      {error ? <Notice tone="warn">{error}</Notice> : null}
      {!data ? (
        <p className="text-xs text-muted" role="status">
          Loading claims…
        </p>
      ) : (
        <>
          <p className="text-xs text-muted">
            {data.claims.length} factual claim{data.claims.length === 1 ? "" : "s"} in version {data.current_version}.
            {excluded.length ? (
              <>
                {" "}
                Not claims, so not checked:{" "}
                {excluded.map(([k, n], i) => (
                  <span key={k}>
                    {i ? ", " : ""}
                    {n} {KIND_LABEL[k] ?? k}
                  </span>
                ))}
                .
              </>
            ) : null}
            {!data.review_version ? " This script was checked by the older validator; Verify claims rechecks it." : null}
          </p>
          {shown.length ? (
            <ul className="flex flex-col gap-2">
              {shown.map((claim, i) => (
                <ClaimRow
                  key={claim.id ?? `${i}:${claim.text}`}
                  claim={claim}
                  readOnly={readOnly}
                  busy={busy === claim.id}
                  onRecheck={() => void act(claim)}
                  onCorrect={(text) => void act(claim, text)}
                />
              ))}
            </ul>
          ) : (
            <p className="text-xs text-muted">No claims in this view.</p>
          )}
        </>
      )}
      </div>
    </Card>
  );
}
