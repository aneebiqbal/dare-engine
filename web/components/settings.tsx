"use client";

import { useEffect, useState } from "react";
import { api, type Me, type Settings } from "@/lib/api";
import { Badge, Button, Card, Field, Input, Notice, PageState, Select, useToast } from "@/components/ui";

/**
 * The creator's editing defaults (Mission 032.2). Extracted from the old
 * account card so Settings can be organised by what a creator is trying to do
 * rather than by where the row lives.
 */
export function PreferencesCard({ initial, loadError }: { initial?: Settings | null; loadError?: boolean }) {
  const [settings, setSettings] = useState<Settings | null>(initial ?? null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const toast = useToast();

  useEffect(() => {
    if (initial !== undefined) return;
    api.settings().then(setSettings).catch(() => setError("Could not load your preferences."));
  }, [initial]);

  async function savePreferences() {
    if (!settings) return;
    setBusy(true);
    setError(null);
    try {
      await api.updateSettings({
        caption_style: settings.caption_style,
        layout_preference: settings.layout_preference,
        voice_over_default: settings.voice_over_default,
        voice: settings.voice,
      });
      toast("Preferences saved", "success");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not save");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card>
      <div className="flex flex-col gap-4">
        <h3 className="app-h3">Editing defaults</h3>
        {loadError ? <Notice tone="warn">Could not load your preferences.</Notice> : null}
        {error ? <Notice tone="warn">{error}</Notice> : null}
        <Field label="Caption style">
          <Select
            value={settings?.caption_style ?? "word"}
            onChange={(e) => setSettings((s) => (s ? { ...s, caption_style: e.target.value } : s))}
          >
            <option value="word">Word highlight</option>
            <option value="none">None</option>
          </Select>
        </Field>
        <Field label="Layout preference">
          <Select
            value={settings?.layout_preference ?? "rotate"}
            onChange={(e) => setSettings((s) => (s ? { ...s, layout_preference: e.target.value } : s))}
          >
            <option value="rotate">Rotate</option>
            <option value="blur_fit">Blur fit</option>
            <option value="center_crop">Centre crop</option>
          </Select>
        </Field>
        <Field label="Default voice">
          <Input
            value={settings?.voice ?? ""}
            onChange={(e) => setSettings((s) => (s ? { ...s, voice: e.target.value } : s))}
            placeholder="en_US-amy-medium"
          />
        </Field>
        <label className="flex items-center gap-3 text-sm">
          <input
            type="checkbox"
            className="h-4 w-4 accent-[var(--accent)]"
            checked={settings?.voice_over_default ?? false}
            onChange={(e) => setSettings((s) => (s ? { ...s, voice_over_default: e.target.checked } : s))}
          />
          Start new clips with voice-over on
        </label>
        <Button variant="outline" onClick={savePreferences} disabled={busy || !settings}>
          Save preferences
        </Button>
      </div>
    </Card>
  );
}

export function Settings({ user, initial, loadError }: { user: Me; initial: Settings | null; loadError?: boolean }) {
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function changePassword() {
    setBusy(true);
    setNotice(null);
    setError(null);
    try {
      await api.changePassword(current, next);
      setNotice("Password changed. Other devices signed out.");
      setCurrent("");
      setNext("");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not change password");
    } finally {
      setBusy(false);
    }
  }

  return (
    <PageState
      loading={false}
      error={loadError ? "Could not load your settings. Try again in a moment." : null}
      empty={false}
    >
      {initial && (
        <div className="grid gap-4 lg:grid-cols-2">
          <Card>
            <div className="flex flex-col gap-4">
              <Badge tone="muted">{initial.plan} plan</Badge>
              <div className="flex flex-col gap-1 text-sm">
                <span className="text-muted">Signed in as</span>
                <span className="font-medium">{user.email}</span>
                <span className="text-xs text-muted">{user.display_name}</span>
              </div>
              <Field label="Clips used" hint={`${initial.clips_used} of ${initial.clips_limit}`}>
                <Input value={String(initial.clips_used)} readOnly />
              </Field>
              <p className="text-xs text-muted">
                Export and account deletion are under Privacy below.
              </p>
            </div>
          </Card>

          <Card>
            <div className="flex flex-col gap-4">
              <h3 className="app-h3">Change password</h3>
              <Field label="Current password">
                <Input type="password" value={current} onChange={(e) => setCurrent(e.target.value)} />
              </Field>
              <Field label="New password" hint="At least 10 characters.">
                <Input type="password" value={next} onChange={(e) => setNext(e.target.value)} />
              </Field>
              {notice && <Notice>{notice}</Notice>}
              {error && <Notice tone="warn">{error}</Notice>}
              <Button onClick={changePassword} disabled={busy || !current || !next}>
                Change password
              </Button>
            </div>
          </Card>
        </div>
      )}
    </PageState>
  );
}
