"use client";

import { useState } from "react";
import {
  Badge,
  Button,
  Card,
  Dialog,
  Eyebrow,
  EmptyState,
  Field,
  Input,
  Mark,
  Notice,
  PageState,
  Progress,
  Select,
  Skeleton,
  Stat,
  Status,
  StatusDot,
  Table,
  Tabs,
  Textarea,
  Td,
  Tr,
  useToast,
} from "@/components/ui";
import { ThemeToggle } from "@/components/theme";
import { Metric, Pipeline, ProgressCard, WorkQueue } from "@/components/work";
import { Icon } from "@/components/icons";
import { Logo } from "@/components/landing/primitives";

const NAV = [
  { href: "#" as const, label: "Today", active: false },
  { href: "#channels" as const, label: "Channels", active: true },
  { href: "#research" as const, label: "Research", active: false },
  { href: "#production" as const, label: "Production", active: false },
  { href: "#clips" as const, label: "Clips", active: false },
  { href: "#settings" as const, label: "Settings", active: false },
];

export default function Styleguide() {
  const [tab, setTab] = useState("one");
  const [open, setOpen] = useState(false);
  const toast = useToast();

  return (
    <main className="mx-auto flex min-h-[100dvh] w-full max-w-[72rem] flex-col gap-12 px-[clamp(1.25rem,4vw,3rem)] py-12">
      <header className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-col gap-3">
          <Eyebrow>Styleguide</Eyebrow>
          <h1 className="app-h1">Clipdesk design system</h1>
        </div>
        <ThemeToggle />
      </header>

      <p className="max-w-2xl text-sm leading-relaxed text-muted">
        Every component from the Clipdesk UI system. Toggle the theme to check
        both porcelain and graphite; the tokens are the same in each.
      </p>

      <section className="flex flex-col gap-4">
        <h2 className="app-h2">Buttons</h2>
        <div className="flex flex-wrap gap-3">
          <Button>Primary</Button>
          <Button variant="secondary">Secondary</Button>
          <Button variant="outline">Outline</Button>
          <Button variant="ghost">Ghost</Button>
          <Button variant="danger">Destructive</Button>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <Button size="sm">Small</Button>
          <Button size="md">Medium</Button>
          <Button size="lg">Large</Button>
          <Button disabled>Disabled</Button>
        </div>
      </section>

      <section className="flex flex-col gap-4">
        <h2 className="app-h2">Status labels</h2>
        <div className="flex flex-wrap gap-3">
          <Status kind="running">Running</Status>
          <Status kind="queued">Queued</Status>
          <Status kind="done">Done</Status>
          <Status kind="failed">Failed</Status>
          <Status kind="paused">Paused</Status>
          <Status kind="live">Live</Status>
          <Status kind="preview">Preview</Status>
          <Status kind="experimental">Experimental</Status>
          <Status kind="planned">Planned</Status>
        </div>
        <div className="flex flex-wrap gap-3">
          <Badge>Mission</Badge>
          <Badge tone="accent">Daily</Badge>
          <Badge tone="success">Ready</Badge>
          <Badge tone="danger">Failed</Badge>
          <Badge tone="needs">Needs you</Badge>
        </div>
        <div className="flex flex-wrap gap-6">
          <span className="flex items-center gap-2 text-sm"><StatusDot tone="success" label="Ready" /> Ready</span>
          <span className="flex items-center gap-2 text-sm"><StatusDot tone="danger" label="Failed" /> Failed</span>
          <span className="flex items-center gap-2 text-sm"><StatusDot tone="accent" label="Live" /> Live</span>
          <span className="flex items-center gap-2 text-sm"><StatusDot label="Idle" /> Idle</span>
        </div>
      </section>

      <section className="flex flex-col gap-4">
        <h2 className="app-h2">Type</h2>
        <div className="flex flex-col gap-3">
          <p className="app-h1">Page title</p>
          <p className="app-h2">Section title</p>
          <p className="app-h3">Card title</p>
          <p className="max-w-[70ch] text-base leading-[1.55]">
            Body copy is Geist at 0.9375rem. The one emphasised word in a headline is
            <span className="app-serif"> Instrument Serif Italic</span>, never in body text.
          </p>
          <p>
            The single most important word carries the highlighter:{" "}
            <Mark>three ideas</Mark>.
          </p>
          <p className="folio">Label — mono uppercase 0.72rem</p>
          <Eyebrow>Section index</Eyebrow>
        </div>
      </section>

      <section className="flex flex-col gap-4">
        <h2 className="app-h2">Inputs</h2>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Title">
            <Input placeholder="A title" />
          </Field>
          <Field label="With error" error="Required">
            <Input aria-invalid="true" />
          </Field>
        </div>
        <Textarea rows={3} placeholder="Description" />
        <Field label="Choice">
          <Select>
            <option value="one">One</option>
            <option value="two">Two</option>
          </Select>
        </Field>
      </section>

      <section className="flex flex-col gap-4">
        <h2 className="app-h2">Cards</h2>
        <div className="grid gap-4 sm:grid-cols-2">
          <Card>
            <div className="flex flex-col gap-2">
              <Badge tone="accent">m_0214</Badge>
              <h3 className="app-h3">Can you outrun five stars on a bicycle?</h3>
              <p className="text-sm text-muted">Lose the wanted level without leaving the bike.</p>
            </div>
          </Card>
          <Card className="shadow-float rotate-[-0.6deg]">
            <div className="flex flex-col gap-2">
              <Badge tone="success">The one that matters</Badge>
              <h3 className="app-h3">The hard offset shadow</h3>
              <p className="text-sm text-muted">
                One card per page may use the offset shadow and a rotation of at most 1.5deg.
              </p>
            </div>
          </Card>
        </div>
      </section>

      <section className="flex flex-col gap-4">
        <h2 className="app-h2">Navigation</h2>
        <nav
          aria-label="Sample"
          className="flex w-fit flex-col gap-1 rounded-md border border-border bg-surface p-2"
        >
          {NAV.map((item) => (
            <a
              key={item.label}
              href={item.href}
              aria-current={item.active ? "page" : undefined}
              className={`flex items-center gap-2.5 rounded-full px-3 py-2.5 text-sm transition ${
                item.active ? "bg-surface-2 text-text" : "text-muted hover:bg-surface-2 hover:text-text"
              }`}
            >
              {item.active ? (
                <span aria-hidden className="h-1.5 w-1.5 rounded-full bg-hi ring-1 ring-text" />
              ) : null}
              {item.label}
            </a>
          ))}
        </nav>
      </section>

      <section className="flex flex-col gap-4">
        <h2 className="app-h2">Tabs</h2>
        <Tabs
          tabs={[{ id: "one", label: "One" }, { id: "two", label: "Two" }]}
          active={tab}
          onChange={setTab}
        />
      </section>

      <section className="flex flex-col gap-4">
        <h2 className="app-h2">Table</h2>
        <Table head={["Clip", "State", "Views"]}>
          <Tr>
            <Td>5 STARS. ONE BICYCLE.</Td>
            <Td>
              <Badge tone="success">ready</Badge>
            </Td>
            <Td className="text-right font-mono">1,204</Td>
          </Tr>
          <Tr>
            <Td>NO BRAKES. NO PROBLEM.</Td>
            <Td>
              <Badge>rendering</Badge>
            </Td>
            <Td className="text-right font-mono">—</Td>
          </Tr>
        </Table>
      </section>

      <section className="flex flex-col gap-4">
        <h2 className="app-h2">States</h2>
        <PageState loading>
          <span />
        </PageState>
        <PageState error="The API could not be reached.">
          <span />
        </PageState>
        <PageState empty>
          <span />
        </PageState>
        <EmptyState
          title="Nothing here yet"
          body="A small original line illustration, one sentence and one primary action."
          action={<Button size="sm">New channel</Button>}
        />
        <Skeleton className="h-20" />
      </section>

      <section className="flex flex-col gap-4">
        <h2 className="app-h2">Work kit</h2>
        <div className="grid gap-4 sm:grid-cols-3">
          <Card>
            <Stat label="Views" value="1,204" hint="last 30 days" />
          </Card>
          <Card>
            <Metric label="Host RAM" value="18.4 / 32 GB" hint="58% used" />
          </Card>
          <Card>
            <ProgressCard
              title="Friday stream — GTA"
              status="running"
              progress={50}
              stage="analyzing"
              meta="5 candidates"
            />
          </Card>
        </div>
        <Pipeline steps={["fetch", "write", "store"]} current={1} label="Research progress" />
        <Pipeline
          steps={["planned", "recording", "imported", "analyzing", "clips_ready", "reviewed", "exported"]}
          current={3}
          label="Project stage"
        />
        <Card>
          <WorkQueue
            items={[
              { id: "1", title: "detect_moments", subtitle: "transcribe", status: "running", meta: "45%" },
              { id: "2", title: "render_clip", subtitle: "failed", status: "failed", meta: "render" },
            ]}
          />
        </Card>
        <Progress value={64} label="Render progress" />
        <Notice>Rendering uses the local FFmpeg pipeline.</Notice>
        <Notice tone="warn">The last refresh failed. Showing saved data.</Notice>
      </section>

      <section className="flex flex-col gap-4">
        <h2 className="app-h2">Logo &amp; icons</h2>
        <div className="flex flex-wrap items-center gap-6">
          <Logo size={32} />
          <Logo size={20} />
          <div className="flex flex-wrap items-center gap-4 text-muted">
            {["grid", "search", "film", "chart", "gear", "clock", "check", "arrow", "download", "spark"].map((n) => (
              <Icon key={n} name={n} size={20} aria-label={n} />
            ))}
          </div>
        </div>
      </section>

      <section className="flex flex-col gap-4">
        <h2 className="app-h2">Dialog &amp; toast</h2>
        <div className="flex flex-wrap gap-3">
          <Button variant="outline" onClick={() => setOpen(true)}>
            Open dialog
          </Button>
          <Button variant="outline" onClick={() => toast("Saved", "success")}>
            Show toast
          </Button>
        </div>
        <div className="grid gap-4 sm:grid-cols-2">
          <div className="rounded-sheet border border-border bg-surface p-6 shadow-float">
            <h3 className="app-h3 mb-4">Dialog preview</h3>
            <p className="mb-5 text-sm text-muted">Rendered with <code>--shadow-float</code> and a 28px radius.</p>
            <div className="flex justify-end gap-3">
              <Button variant="ghost" onClick={() => setOpen(false)}>
                Cancel
              </Button>
              <Button variant="danger" onClick={() => setOpen(false)}>
                Delete
              </Button>
            </div>
          </div>
          <div className="flex items-start justify-center rounded-md border border-border bg-surface p-6">
            <div role="status" className="rounded-lg border border-border bg-surface px-4 py-3 text-sm shadow-float">
              Toast preview — Saved
            </div>
          </div>
        </div>
        <Dialog open={open} onClose={() => setOpen(false)} title="Delete clip?">
          <p className="mb-5 text-sm text-muted">This removes the clip and its files.</p>
          <div className="flex justify-end gap-3">
            <Button variant="ghost" onClick={() => setOpen(false)}>
              Cancel
            </Button>
            <Button variant="danger" onClick={() => setOpen(false)}>
              Delete
            </Button>
          </div>
        </Dialog>
      </section>

      <section className="flex flex-col gap-4">
        <h2 className="app-h2">Motion</h2>
        <div className="flex flex-wrap gap-3">
          <span className="animate-entry inline-flex rounded-full border border-border bg-surface px-4 py-2 text-sm">
            Page enter — rise 12px, 420ms
          </span>
          <span className="animate-pop inline-flex rounded-full border border-border bg-surface px-4 py-2 text-sm">
            List item pop — scale 0.96, 420ms
          </span>
          <span className="animate-live inline-flex h-2 w-2 rounded-full bg-hi ring-1 ring-text" />
        </div>
      </section>
    </main>
  );
}
