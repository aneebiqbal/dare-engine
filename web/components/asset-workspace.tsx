"use client";

import { useCallback, useEffect, useMemo, useState } from "react";

import { api, type AssetWorkspace, type SceneAsset } from "@/lib/api";
import { errorMessage } from "@/lib/research-api";
import {
  Badge,
  Button,
  Card,
  Dialog,
  EmptyState,
  Field,
  Input,
  Notice,
  PageState,
  Select,
  Skeleton,
  Textarea,
  useToast,
} from "@/components/ui";

const RIGHTS: Record<string, { label: string; tone: "success" | "needs" | "accent" | "muted" }> = {
  ready_to_use: { label: "Ready to use", tone: "success" },
  attribution_required: { label: "Attribution required", tone: "needs" },
  reference_only: { label: "Reference only", tone: "muted" },
  creator_must_record: { label: "You record this", tone: "accent" },
  creator_must_create: { label: "You create this", tone: "accent" },
  rights_unknown: { label: "Rights unknown", tone: "muted" },
};

const AVAILABILITY: Record<string, { label: string; tone: "success" | "danger" | "muted" }> = {
  available: { label: "Available", tone: "success" },
  unavailable: { label: "Unreachable", tone: "danger" },
  unknown: { label: "Unchecked", tone: "muted" },
};

const KINDS = [
  "reference_image",
  "stock_footage",
  "public_domain",
  "creative_commons",
  "official_docs",
  "open_source_graphic",
  "sound_effect",
  "music",
  "screen_recording",
  "original_footage",
  "thumbnail",
];

const RIGHTS_OPTIONS = [
  "ready_to_use",
  "attribution_required",
  "reference_only",
  "creator_must_record",
  "creator_must_create",
  "rights_unknown",
];

type Draft = {
  scene_key: string;
  scene_label: string;
  kind: string;
  title: string;
  source_url: string;
  source_name: string;
  rights_status: string;
  attribution: string;
  preview_url: string;
  purpose: string;
  action: string;
};

const EMPTY: Draft = {
  scene_key: "",
  scene_label: "",
  kind: "reference_image",
  title: "",
  source_url: "",
  source_name: "",
  rights_status: "rights_unknown",
  attribution: "",
  preview_url: "",
  purpose: "",
  action: "",
};

function RightsBadge({ status }: { status: string }) {
  const meta = RIGHTS[status] ?? RIGHTS.rights_unknown;
  return <Badge tone={meta.tone}>{meta.label}</Badge>;
}

function AssetRow({
  asset,
  onChanged,
}: {
  asset: SceneAsset;
  onChanged: () => void;
}) {
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const availability = AVAILABILITY[asset.availability] ?? AVAILABILITY.unknown;

  async function verify() {
    setBusy(true);
    try {
      const r = await api.verifyAsset(asset.idea_id, asset.id);
      toast(`${r.availability === "available" ? "Link resolves" : r.availability === "unavailable" ? "Link unreachable" : "Could not check link"}: ${r.note}`, r.availability === "available" ? "success" : "info");
      onChanged();
    } catch (e) {
      toast(errorMessage(e, "Could not check the link"), "danger");
    } finally {
      setBusy(false);
    }
  }

  async function remove() {
    setBusy(true);
    try {
      await api.deleteAsset(asset.idea_id, asset.id);
      toast("Asset removed", "success");
      onChanged();
    } catch (e) {
      toast(errorMessage(e, "Could not remove the asset"), "danger");
    } finally {
      setBusy(false);
      setConfirming(false);
    }
  }

  return (
    <li className="flex flex-col gap-2 border-b border-border py-3 last:border-0">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="text-sm font-medium leading-snug">{asset.title}</p>
          <p className="text-xs text-muted">
            {asset.kind.replace(/_/g, " ")}
            {asset.source_name ? ` · ${asset.source_name}` : ""}
          </p>
        </div>
        <div className="flex shrink-0 flex-wrap items-center gap-1.5">
          <RightsBadge status={asset.rights_status} />
          <Badge tone={availability.tone}>{availability.label}</Badge>
        </div>
      </div>

      {asset.purpose ? <p className="text-xs text-muted">{asset.purpose}</p> : null}
      {asset.action ? (
        <p className="text-xs text-text">
          <span className="font-mono text-[0.66rem] uppercase tracking-[0.1em] text-muted">Do this · </span>
          {asset.action}
        </p>
      ) : null}
      {asset.attribution ? (
        <p className="text-xs text-muted">
          <span className="font-mono text-[0.66rem] uppercase tracking-[0.1em]">Credit · </span>
          {asset.attribution}
        </p>
      ) : null}

      {asset.preview_url ? (
        // eslint-disable-next-line @next/next/no-img-element
        <img
          src={asset.preview_url}
          alt={asset.title}
          className="h-20 w-32 rounded-md border border-border object-cover"
          loading="lazy"
        />
      ) : null}

      <div className="flex flex-wrap items-center gap-2">
        {asset.source_url ? (
          <a
            href={asset.source_url}
            target="_blank"
            rel="noreferrer"
            className="inline-flex min-h-[2.75rem] items-center text-xs text-accent hover:underline"
          >
            Open source
          </a>
        ) : null}
        {asset.source_url ? (
          <Button size="sm" variant="outline" disabled={busy} onClick={() => void verify()}>
            Check link
          </Button>
        ) : null}
        {confirming ? (
          <>
            <Button size="sm" variant="danger" disabled={busy} onClick={() => void remove()}>
              Confirm remove
            </Button>
            <Button size="sm" variant="ghost" disabled={busy} onClick={() => setConfirming(false)}>
              Keep
            </Button>
          </>
        ) : (
          <Button size="sm" variant="ghost" disabled={busy} onClick={() => setConfirming(true)}>
            Remove
          </Button>
        )}
      </div>
    </li>
  );
}

export function AssetWorkspace({ ideaId }: { ideaId: string }) {
  const toast = useToast();
  const [data, setData] = useState<AssetWorkspace | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [editing, setEditing] = useState<SceneAsset | null>(null);
  const [adding, setAdding] = useState(false);
  const [draft, setDraft] = useState<Draft>(EMPTY);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      setData(await api.assetWorkspace(ideaId));
      setError(null);
    } catch (e) {
      setError(errorMessage(e, "Could not load the visual assets"));
    } finally {
      setLoading(false);
    }
  }, [ideaId]);

  useEffect(() => {
    void load();
  }, [load]);

  const scenes = data?.scenes ?? [];
  const suggestions = data?.suggestions ?? [];
  const counts = data?.counts;

  const sceneOptions = useMemo(
    () => scenes.map((s) => ({ value: s.key, label: `${s.index}. ${s.beat}` })),
    [scenes],
  );

  function openAdd() {
    setDraft({ ...EMPTY, scene_key: sceneOptions[0]?.value ?? "" });
    setAdding(true);
  }

  function openEdit(asset: SceneAsset) {
    setDraft({
      scene_key: asset.scene_key,
      scene_label: asset.scene_label ?? "",
      kind: asset.kind,
      title: asset.title,
      source_url: asset.source_url ?? "",
      source_name: asset.source_name ?? "",
      rights_status: asset.rights_status,
      attribution: asset.attribution ?? "",
      preview_url: asset.preview_url ?? "",
      purpose: asset.purpose ?? "",
      action: asset.action ?? "",
    });
    setEditing(asset);
  }

  async function save() {
    setBusy(true);
    try {
      const fields: Record<string, unknown> = {
        scene_key: draft.scene_key,
        scene_label: draft.scene_label || undefined,
        kind: draft.kind,
        title: draft.title.trim(),
        source_url: draft.source_url.trim() || undefined,
        source_name: draft.source_name.trim() || undefined,
        rights_status: draft.rights_status,
        attribution: draft.attribution.trim() || undefined,
        preview_url: draft.preview_url.trim() || undefined,
        purpose: draft.purpose.trim() || undefined,
        action: draft.action.trim() || undefined,
      };
      if (editing) {
        await api.patchAsset(ideaId, editing.id, fields);
        toast("Asset updated", "success");
      } else {
        await api.addAsset(ideaId, fields);
        toast("Asset added", "success");
      }
      setAdding(false);
      setEditing(null);
      await load();
    } catch (e) {
      toast(errorMessage(e, "Could not save the asset"), "danger");
    } finally {
      setBusy(false);
    }
  }

  async function useSuggestion(s: AssetWorkspace["suggestions"][number]) {
    setDraft({
      ...EMPTY,
      scene_key: s.scene_key,
      scene_label: s.scene_label,
      kind: s.kind,
      title: s.title,
      rights_status: s.rights_status,
      purpose: s.purpose ?? "",
      action: s.action ?? "",
    });
    setAdding(true);
  }

  const form = (
    <div className="flex flex-col gap-3">
      <Field label="Scene">
        <Select
          value={draft.scene_key}
          onChange={(e) => setDraft({ ...draft, scene_key: e.target.value })}
        >
          {sceneOptions.map((o) => (
            <option key={o.value} value={o.value}>
              {o.label}
            </option>
          ))}
        </Select>
      </Field>
      <Field label="Title">
        <Input
          value={draft.title}
          onChange={(e) => setDraft({ ...draft, title: e.target.value })}
          placeholder="What this asset is"
        />
      </Field>
      <div className="grid grid-cols-2 gap-3">
        <Field label="Kind">
          <Select value={draft.kind} onChange={(e) => setDraft({ ...draft, kind: e.target.value })}>
            {KINDS.map((k) => (
              <option key={k} value={k}>
                {k.replace(/_/g, " ")}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Rights">
          <Select
            value={draft.rights_status}
            onChange={(e) => setDraft({ ...draft, rights_status: e.target.value })}
          >
            {RIGHTS_OPTIONS.map((r) => (
              <option key={r} value={r}>
                {(RIGHTS[r] ?? RIGHTS.rights_unknown).label}
              </option>
            ))}
          </Select>
        </Field>
      </div>
      <Field label="Source URL" hint="A real link you checked. Leave empty for something you will record or create.">
        <Input
          value={draft.source_url}
          onChange={(e) => setDraft({ ...draft, source_url: e.target.value })}
          placeholder="https://…"
          inputMode="url"
        />
      </Field>
      <Field label="Source name">
        <Input
          value={draft.source_name}
          onChange={(e) => setDraft({ ...draft, source_name: e.target.value })}
          placeholder="e.g. Wikimedia Commons, Pixabay"
        />
      </Field>
      {draft.rights_status === "attribution_required" ? (
        <Field label="Attribution" hint="The credit line you will show.">
          <Input
            value={draft.attribution}
            onChange={(e) => setDraft({ ...draft, attribution: e.target.value })}
          />
        </Field>
      ) : null}
      <Field label="Preview URL" hint="Optional. Only a real image link; never a fabricated thumbnail.">
        <Input
          value={draft.preview_url}
          onChange={(e) => setDraft({ ...draft, preview_url: e.target.value })}
          inputMode="url"
        />
      </Field>
      <Field label="Purpose">
        <Textarea
          className="min-h-[3.5rem]"
          value={draft.purpose}
          onChange={(e) => setDraft({ ...draft, purpose: e.target.value })}
        />
      </Field>
      <Field label="Creator action" hint="What you must record or create if this is not a usable file.">
        <Textarea
          className="min-h-[3.5rem]"
          value={draft.action}
          onChange={(e) => setDraft({ ...draft, action: e.target.value })}
        />
      </Field>
      <div className="flex flex-wrap justify-end gap-2 pt-1">
        <Button variant="ghost" onClick={() => { setAdding(false); setEditing(null); }}>
          Cancel
        </Button>
        <Button disabled={busy || !draft.title.trim()} onClick={() => void save()}>
          {busy ? "Saving…" : editing ? "Save changes" : "Add asset"}
        </Button>
      </div>
    </div>
  );

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <h2 className="text-sm font-semibold">Visual assets</h2>
          {counts ? (
            <div className="flex flex-wrap items-center gap-1.5">
              <Badge tone="success">{counts.usable} usable</Badge>
              {counts.attribution ? <Badge tone="needs">{counts.attribution} credit</Badge> : null}
              {counts.creator_action ? <Badge tone="accent">{counts.creator_action} to produce</Badge> : null}
              {counts.unknown ? <Badge tone="muted">{counts.unknown} unverified</Badge> : null}
            </div>
          ) : null}
        </div>
        <div className="flex items-center gap-2">
          <Button size="sm" variant="outline" onClick={() => void load()}>
            Refresh
          </Button>
          <Button size="sm" variant="outline" onClick={openAdd}>
            Add an asset
          </Button>
        </div>
      </div>

      {error ? <Notice tone="warn">{error}</Notice> : null}

      <PageState
        loading={loading}
        error={data ? null : error}
        empty={!loading && scenes.length === 0}
        emptyTitle="No script scenes yet"
        emptyBody="Write the script first; each scene's visual requirement becomes an asset slot."
      >
        {suggestions.length ? (
          <Card className="border-accent/30 bg-surface-2">
            <span className="font-mono text-[0.66rem] uppercase tracking-[0.14em] text-muted">
              Needs original footage
            </span>
            <ul className="mt-2 flex flex-col gap-2">
              {suggestions.map((s) => (
                <li
                  key={s.scene_key}
                  className="flex flex-wrap items-start justify-between gap-2 border-b border-border pb-2 last:border-0"
                >
                  <div className="min-w-0">
                    <p className="text-sm font-medium">{s.scene_label}</p>
                    <p className="text-xs text-muted">{s.action}</p>
                  </div>
                  <Button size="sm" variant="outline" onClick={() => void useSuggestion(s)}>
                    Add as a recording task
                  </Button>
                </li>
              ))}
            </ul>
          </Card>
        ) : null}

        {scenes.map((scene) => (
          <Card key={scene.key} className="flex flex-col gap-2">
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <div className="min-w-0">
                <h3 className="text-sm font-semibold">
                  {scene.index}. {scene.beat}
                </h3>
                {scene.purpose ? <p className="text-xs text-muted">{scene.purpose}</p> : null}
              </div>
              {scene.duration_seconds ? (
                <span className="font-mono text-[0.66rem] uppercase tracking-[0.1em] text-muted">
                  {Math.round(scene.duration_seconds)}s
                </span>
              ) : null}
            </div>
            {scene.visual ? (
              <p className="text-xs text-muted">
                <span className="font-mono text-[0.66rem] uppercase tracking-[0.1em] text-text">Show · </span>
                {scene.visual}
              </p>
            ) : null}
            {scene.assets.length === 0 ? (
              <p className="text-xs text-muted">
                No asset recorded for this scene yet.
              </p>
            ) : (
              <ul className="flex flex-col">
                {scene.assets.map((asset) => (
                  <div key={asset.id} className="group relative">
                    <AssetRow asset={asset} onChanged={() => void load()} />
                    <button
                      type="button"
                      onClick={() => openEdit(asset)}
                      aria-label={`Edit ${asset.title}`}
                      className="absolute right-0 top-3 min-h-[2.75rem] min-w-[2.75rem] rounded-full border border-border bg-surface px-2.5 py-1 text-xs opacity-0 transition group-hover:opacity-100 focus-visible:opacity-100 hover:bg-surface-2"
                    >
                      Edit
                    </button>
                  </div>
                ))}
              </ul>
            )}
          </Card>
        ))}

        {data?.unlinked?.length ? (
          <Card>
            <h3 className="mb-2 text-sm font-semibold">Unlinked to a current scene</h3>
            <p className="mb-2 text-xs text-muted">
              These belong to an earlier script version. They are kept, not deleted.
            </p>
            <ul className="flex flex-col">
              {data.unlinked.map((asset) => (
                <AssetRow key={asset.id} asset={asset} onChanged={() => void load()} />
              ))}
            </ul>
          </Card>
        ) : null}
      </PageState>

      <Dialog open={adding || editing !== null} onClose={() => { setAdding(false); setEditing(null); }} title={editing ? "Edit asset" : "Add a visual asset"}>
        {form}
      </Dialog>
    </div>
  );
}
