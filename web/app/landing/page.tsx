import Link from "next/link";
import fs from "node:fs";
import path from "node:path";
import type { ReactNode } from "react";
import { Badge, Card, Eyebrow } from "@/components/ui";

export const dynamic = "force-dynamic";

/* ------------------------------------------------------------------ release */

type Download = {
  id: string;
  title: string;
  body: string;
  requirements: string;
  file: string;
  url: string;
  size: number;
  sha256: string;
};

type Manifest = {
  version: string;
  web_portal_url: string;
  demo_clip: { file: string; url: string };
  downloads: Download[];
};

const EMPTY: Manifest = {
  version: "",
  web_portal_url: "",
  demo_clip: { file: "", url: "" },
  downloads: [],
};

function readManifest(): Manifest {
  try {
    const raw = fs.readFileSync(
      path.join(process.cwd(), "releases", "manifest.json"),
      "utf8",
    );
    return { ...EMPTY, ...(JSON.parse(raw) as Partial<Manifest>) };
  } catch {
    return EMPTY;
  }
}

/** A local public file if it exists, else an explicit CDN URL, else null. */
function asset(href: { file: string; url: string }): string | null {
  if (href.url) return href.url;
  if (!href.file) return null;
  const name = path.basename(href.file);
  const onDisk = path.join(process.cwd(), "public", "downloads", name);
  return fs.existsSync(onDisk) ? `/downloads/${name}` : null;
}

function size(bytes: number): string {
  if (!bytes) return "";
  const mb = bytes / (1024 * 1024);
  return mb >= 1 ? `${mb.toFixed(1)} MB` : `${Math.round(bytes / 1024)} KB`;
}

/* ------------------------------------------------------------------ content */

const NAV = [
  ["#today", "Intelligence"],
  ["#production", "Production"],
  ["#clips", "Clips"],
  ["#local-ai", "Local AI"],
  ["#pricing", "Pricing"],
  ["#download", "Download"],
  ["#faq", "FAQ"],
];

const STATUS: { label: string; value: string; note: string; tone: "success" | "needs" | "muted" }[] = [
  {
    label: "Local engine",
    value: "Built",
    note: "transcription, moment detection, captions and 9:16 render — proven on real recordings",
    tone: "success",
  },
  {
    label: "macOS app",
    value: "Unsigned",
    note: "0.1.0 .dmg builds on Apple Silicon; not notarized. No Windows installer yet.",
    tone: "needs",
  },
  {
    label: "Creator research",
    value: "Partial",
    note: "live YouTube proved; Reddit unconfigured; hosted AI unavailable — local models work",
    tone: "needs",
  },
  {
    label: "Cloud service",
    value: "Not yet available",
    note: "no hosted deployment; billing is not configured",
    tone: "muted",
  },
  {
    label: "Publishing",
    value: "Manual",
    note: "no platform posting; the calendar holds a manual marker",
    tone: "muted",
  },
  {
    label: "Multi-niche + channels",
    value: "Planned",
    note: "research is scoped to games; channel OAuth is not built",
    tone: "muted",
  },
];

const PRODUCTION: [string, string, string][] = [
  ["01", "Research", "permitted public sources"],
  ["02", "Sourced idea", "citation and score"],
  ["03", "Mission card", "hook and win condition"],
  ["04", "Calendar", "cadence guardrail"],
  ["05", "Record", "OBS or bundled recorder"],
  ["06", "Clip", "detect, score, cut, caption"],
  ["07", "Review", "edit text and timing"],
  ["08", "Publish", "manual platform marker"],
];

const CLIPS: [string, string, string][] = [
  ["01", "Import", "SSD over the host bridge, direct upload, or record"],
  ["02", "Transcribe", "MLX Whisper on Metal, or CPU fallback"],
  ["03", "Detect", "moment detection and clip grammar"],
  ["04", "Score", "transcript-first rubric; optional sampled vision"],
  ["05", "Caption", "word-by-word karaoke, editable in place"],
  ["06", "Render", "9:16, self-contained, no internal branding"],
  ["07", "Review", "caption editor, then export"],
];

const FAQ: { q: string; a: string }[] = [
  {
    q: "Do I need an internet connection?",
    a: "The local engine does not. Once your models are installed, transcription, moment detection, captioning and rendering run offline on your machine. Research needs internet and source keys, and the planned cloud service needs internet by nature.",
  },
  {
    q: "Do you upload my recordings?",
    a: "No. Clipdesk is local-first: recordings and transcripts stay on your machine, and the cloud holds plans, not media. Original recordings are never overwritten or deleted without explicit authorization. Any upload is an action you choose.",
  },
  {
    q: "Do I need a paid AI account?",
    a: "No. The local models are free and open-weight. The optional hosted AI provider is not available yet, so nothing is billed and no payment keys exist. You install the models you want through Ollama or the MLX Whisper bridge.",
  },
  {
    q: "Which models are supported?",
    a: "Text reasoning: Qwen3-8B (qwen3:8b) via Ollama. Vision: qwen2.5vl:7b as an optional pass. Transcription: MLX Whisper large-v3 and large-v3-turbo on Apple Silicon, with a CPU fallback elsewhere. One heavy model stays resident at a time and an idle watchdog unloads it.",
  },
  {
    q: "Can I connect multiple YouTube channels?",
    a: "Not yet. Channel OAuth, verified ownership and native analytics are specified but not built; the account returns no channels today. Research reads public sources, not your channel data.",
  },
  {
    q: "Which languages are supported?",
    a: "English transcription is proven end to end. Creator profiles support English, Urdu and Urdu-Latin, and caption shaping handles Arabic-script text. Other languages depend on the model you install; Whisper can mislabel quiet game audio, and Clipdesk guards against that.",
  },
  {
    q: "Are platforms certified or partnered?",
    a: "No. Clipdesk has no platform partnerships or certification. Platform targeting follows public platform documentation and is versioned as editorial guidelines, not policy claims. Publishing is a manual step.",
  },
  {
    q: "Do you guarantee views?",
    a: "No. The Editorial Opportunity Score is a deterministic decision aid with cited sources, never a virality prediction. No feature guarantees views, subscribers or revenue.",
  },
  {
    q: "Is there a free tier?",
    a: "The local core is free by design: import, transcription, detection, captions, render, export and local model inference. Optional cloud services are planned, not available, and no billing is configured.",
  },
  {
    q: "What are the system requirements?",
    a: "macOS 13+ on Apple Silicon for the full local engine (MLX Whisper on Metal). A Windows build is documented but not built; CPU fallbacks run elsewhere. The web app runs in any modern browser, and the local stack needs Docker.",
  },
];

/* --------------------------------------------------------------- primitives */

function Section({
  id,
  eyebrow,
  title,
  lede,
  children,
}: {
  id: string;
  eyebrow: string;
  title: string;
  lede?: string;
  children: ReactNode;
}) {
  return (
    <section id={id} className="flex scroll-mt-8 flex-col gap-8 py-16 sm:py-24">
      <div className="flex max-w-3xl flex-col gap-3">
        <Eyebrow>{eyebrow}</Eyebrow>
        <h2 className="text-balance text-[clamp(1.5rem,3vw,2.25rem)] font-semibold leading-[1.05] tracking-[-0.02em]">
          {title}
        </h2>
        {lede && (
          <p className="max-w-2xl text-pretty text-base leading-relaxed text-muted">{lede}</p>
        )}
      </div>
      {children}
    </section>
  );
}

function Steps({
  items,
  columns = "sm:grid-cols-2 lg:grid-cols-4",
}: {
  items: [string, string, string][];
  columns?: string;
}) {
  return (
    <ol className={`grid gap-px overflow-hidden rounded-md bg-border ring-surface ${columns}`}>
      {items.map(([n, title, body]) => (
        <li key={n} className="bg-surface p-4 sm:p-5">
          <span className="font-mono text-xs text-accent">{n}</span>
          <h3 className="mt-2 text-sm font-medium">{title}</h3>
          <p className="mt-1 text-xs leading-relaxed text-muted">{body}</p>
        </li>
      ))}
    </ol>
  );
}

function Fact({
  title,
  body,
  badge,
  tone = "muted",
}: {
  title: string;
  body: string;
  badge: string;
  tone?: "success" | "needs" | "muted";
}) {
  return (
    <div className="flex flex-col gap-1.5 border-b border-border py-3 last:border-b-0">
      <div className="flex items-center justify-between gap-3">
        <h3 className="text-sm font-medium">{title}</h3>
        <Badge tone={tone}>{badge}</Badge>
      </div>
      <p className="text-sm leading-relaxed text-muted">{body}</p>
    </div>
  );
}

function ArrowLink({
  href,
  children,
  download,
}: {
  href: string;
  children: ReactNode;
  download?: boolean;
}) {
  return (
    <a
      href={href}
      download={download}
      className="inline-flex items-center justify-center rounded-md bg-accent px-6 py-3 text-sm font-medium text-accent-ink transition duration-300 ease-out hover:bg-accent/92 active:scale-[0.98]"
    >
      {children}
    </a>
  );
}

function GhostLink({ href, children }: { href: string; children: ReactNode }) {
  return (
    <a
      href={href}
      className="inline-flex items-center justify-center rounded-md px-6 py-3 text-sm font-medium text-text ring-surface transition duration-300 ease-out hover:bg-surface-2 active:scale-[0.98]"
    >
      {children}
    </a>
  );
}

/* -------------------------------------------------------------------- page */

export default function Landing() {
  const manifest = readManifest();
  const portal = manifest.web_portal_url || process.env.NEXT_PUBLIC_WEB_PORTAL || "";
  const downloads = manifest.downloads.map((d) => ({ ...d, href: asset(d) }));
  const hasRelease = manifest.version !== "" || downloads.length > 0;
  const mac = downloads.find((d) => d.id === "mac");

  return (
    <main className="relative flex min-h-[100dvh] flex-col overflow-hidden px-6 py-8 sm:px-10 sm:py-10">
      <div aria-hidden className="pointer-events-none absolute inset-x-0 top-0 h-px bg-accent" />

      <div className="relative mx-auto flex w-full max-w-6xl flex-col gap-16 sm:gap-24">
        {/* ---------------------------------------------------------- header */}
        <header className="flex flex-wrap items-center justify-between gap-4">
          <Link href="/welcome" className="text-sm font-medium tracking-tight text-text">
            clipdesk
          </Link>
          <nav className="flex flex-wrap items-center gap-1" aria-label="Sections">
            {NAV.map(([href, label]) => (
              <a
                key={href}
                href={href}
                className="rounded-md px-3 py-1.5 text-xs text-muted transition duration-300 ease-out hover:bg-surface-2 hover:text-text"
              >
                {label}
              </a>
            ))}
            {portal ? (
              <a
                href={portal}
                className="rounded-md px-3 py-1.5 text-xs text-muted transition duration-300 ease-out hover:bg-surface-2 hover:text-text"
              >
                Web portal
              </a>
            ) : (
              <>
                <Link
                  href="/signup"
                  className="rounded-md px-3 py-1.5 text-xs text-muted transition duration-300 ease-out hover:bg-surface-2 hover:text-text"
                >
                  Sign up
                </Link>
                <Link
                  href="/signin"
                  className="rounded-md px-3 py-1.5 text-xs text-muted transition duration-300 ease-out hover:bg-surface-2 hover:text-text"
                >
                  Sign in
                </Link>
              </>
            )}
          </nav>
        </header>

        {/* ------------------------------------------------------------- hero */}
        <section className="flex flex-col gap-8 pt-8 sm:pt-16">
          <div className="flex max-w-4xl flex-col gap-5">
            <Eyebrow>
              {manifest.version
                ? `Local-first creator intelligence · release ${manifest.version}`
                : "Local-first creator intelligence"}
            </Eyebrow>
            <h1 className="text-balance text-[clamp(2.25rem,6vw,4.5rem)] font-semibold leading-[1.02] tracking-[-0.02em]">
              Know what to create. Find the moments worth sharing. Keep your footage yours.
            </h1>
            <p className="max-w-2xl text-pretty text-base leading-relaxed text-muted sm:text-lg">
              Clipdesk runs on your machine. It reads permitted public sources for ideas, turns
              your recordings into captioned 9:16 clips, and keeps the footage local. The cloud,
              when it exists, holds the plan — not your media.
            </p>
            <div className="flex flex-wrap items-center gap-3 pt-2">
              {mac?.href ? (
                <ArrowLink href={mac.href} download>
                  Download for macOS
                </ArrowLink>
              ) : (
                <ArrowLink href="#download">Get the desktop app</ArrowLink>
              )}
              <GhostLink href="#today">See how it works</GhostLink>
            </div>
            <p className="font-mono text-xs text-muted">
              local engine: built · cloud service: live · billing: not configured
            </p>
          </div>

          {/* ---------------------------------------------------- status board */}
          <div className="flex flex-col gap-3">
            <div className="flex items-center gap-3">
              <span className="folio">Honest status</span>
              <span aria-hidden className="h-px flex-1 bg-border" />
              <Link
                href="/welcome"
                className="font-mono text-xs text-muted transition hover:text-text"
              >
                read the product doc →
              </Link>
            </div>
            <div className="overflow-x-auto rounded-md bg-surface ring-surface">
              <table className="w-full min-w-[640px] text-left text-sm">
                <thead>
                  <tr className="border-b border-border">
                    <th scope="col" className="folio px-4 py-3 font-normal">
                      Surface
                    </th>
                    <th scope="col" className="folio px-4 py-3 font-normal">
                      State
                    </th>
                    <th scope="col" className="folio px-4 py-3 font-normal">
                      What that means
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {STATUS.map((row) => (
                    <tr key={row.label} className="border-b border-border last:border-b-0">
                      <th scope="row" className="px-4 py-3 align-top text-sm font-medium">
                        {row.label}
                      </th>
                      <td className="px-4 py-3 align-top">
                        <Badge tone={row.tone}>{row.value}</Badge>
                      </td>
                      <td className="px-4 py-3 align-top text-sm leading-relaxed text-muted">
                        {row.note}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </section>

        {/* --------------------------------------------------------- today */}
        <Section
          id="today"
          eyebrow="Today's creator intelligence"
          title="Research you can cite, not a black box."
          lede="The research brain reads permitted public sources, writes sourced ideas with their citations, and scores each one with a deterministic rubric. It is an editorial decision aid — never a virality prediction."
        >
          <div className="grid gap-8 lg:grid-cols-12">
            <div className="flex flex-col gap-4 lg:col-span-7">
              <Card>
                <div className="flex h-full flex-col gap-4">
                  <span className="folio">The loop</span>
                  <p className="text-sm leading-relaxed text-muted">
                    YouTube and news are read on a schedule; Reddit joins when its credentials are
                    supplied. Each candidate keeps the source it came from, and the Editorial
                    Opportunity Score applies published rules and gates. Trend lifecycle is
                    classified with explicit missing values rather than guessed.
                  </p>
                  <div className="mt-auto flex flex-wrap gap-2 pt-2">
                    <Badge tone="success">Live YouTube proved</Badge>
                    <Badge tone="needs">Reddit unconfigured</Badge>
                    <Badge tone="muted">Hosted AI unavailable</Badge>
                  </div>
                </div>
              </Card>
              <Card>
                <div className="flex h-full flex-col gap-3">
                  <span className="folio">Proven on real inputs</span>
                  <p className="text-sm leading-relaxed text-muted">
                    A live run fetched ten YouTube sources through a local Ollama model and produced
                    one fully sourced idea with no fallback. Citations are stored and shown, and
                    the schema is validated.
                  </p>
                </div>
              </Card>
            </div>
            <div className="flex flex-col gap-4 lg:col-span-5">
              <Card>
                <div className="flex flex-col gap-1">
                  <Fact
                    title="Sourced ideas"
                    body="Hook, question, win condition and the source it came from."
                    badge="Built"
                    tone="success"
                  />
                  <Fact
                    title="Editorial Opportunity Score"
                    body="Deterministic rubric and gates, unit-tested. Not yet calibrated by human ratings."
                    badge="Built"
                    tone="success"
                  />
                  <Fact
                    title="Trend lifecycle"
                    body="Classification exists; no live multi-source observations yet."
                    badge="Partial"
                    tone="needs"
                  />
                  <Fact
                    title="Versioned platform rules"
                    body="Specified with evidence levels and review dates. The rule store is not built."
                    badge="Spec"
                    tone="muted"
                  />
                </div>
              </Card>
            </div>
          </div>
        </Section>

        {/* ---------------------------------------------------- production */}
        <Section
          id="production"
          eyebrow="Idea to production"
          title="From a sourced idea to a scheduled clip."
          lede="An approved idea becomes a mission card with a hook and a win condition. The creator records against it, the engine cuts the window, and the clip lands in review. Publishing stays a manual step."
        >
          <Steps items={PRODUCTION} />
          <p className="text-sm leading-relaxed text-muted">
            The calendar holds a cadence guardrail and a manual “mark published” marker. No
            platform posting is built, and no platform partnership or certification is claimed.
          </p>
        </Section>

        {/* ---------------------------------------------------------- clips */}
        <Section
          id="clips"
          eyebrow="Recordings to clips"
          title="Your footage in, a finished Short out."
          lede="Import from an SSD, upload a file, or record with OBS or the bundled recorder. The engine transcribes, detects moments, scores them, captions them and renders a 9:16 clip — on your machine."
        >
          <Steps items={CLIPS} columns="sm:grid-cols-2 lg:grid-cols-4" />
          <div className="grid gap-4 lg:grid-cols-3">
            <Card>
              <div className="flex flex-col gap-2">
                <span className="folio">Measured</span>
                <p className="font-mono text-2xl font-semibold tracking-tight">
                  30.17 s
                </p>
                <p className="text-sm leading-relaxed text-muted">
                  MLX Whisper transcribed a 4.9-minute recording (593 words) on Metal.
                </p>
              </div>
            </Card>
            <Card>
              <div className="flex flex-col gap-2">
                <span className="folio">Clip grammar</span>
                <p className="font-mono text-2xl font-semibold tracking-tight">≥ 14 s</p>
                <p className="text-sm leading-relaxed text-muted">
                  Self-contained clips with a cold open, hook, payoff and a clean end. No internal
                  branding.
                </p>
              </div>
            </Card>
            <Card>
              <div className="flex flex-col gap-2">
                <span className="folio">Vision, optional</span>
                <p className="font-mono text-2xl font-semibold tracking-tight">1 / 5 s</p>
                <p className="text-sm leading-relaxed text-muted">
                  A sampled vision model reads about one frame every five seconds, never every
                  frame, and unloads afterward.
                </p>
              </div>
            </Card>
          </div>
        </Section>

        {/* ------------------------------------------------------- local ai */}
        <Section
          id="local-ai"
          eyebrow="Local AI and privacy"
          title="The heavy work stays on your machine."
          lede="Open-weight models run locally. Footage and transcripts never leave the machine, and the cloud holds plans, not media."
        >
          <div className="grid gap-4 lg:grid-cols-3">
            <Card>
              <div className="flex h-full flex-col gap-3">
                <span className="folio">Local models</span>
                <h3 className="text-base font-medium">Free and open-weight</h3>
                <p className="text-sm leading-relaxed text-muted">
                  Qwen3-8B and qwen2.5vl:7b through Ollama; MLX Whisper large-v3 and turbo on Apple
                  Silicon. Models are installed on demand and shown with their size and licence.
                </p>
                <div className="mt-auto flex flex-wrap gap-2 pt-1">
                  <Badge tone="muted">Ollama</Badge>
                  <Badge tone="muted">MLX · Metal</Badge>
                </div>
              </div>
            </Card>
            <Card>
              <div className="flex h-full flex-col gap-3">
                <span className="folio">Memory discipline</span>
                <h3 className="text-base font-medium">One resident at a time</h3>
                <p className="text-sm leading-relaxed text-muted">
                  A shared lane lease keeps one heavy model resident. An idle watchdog unloads it,
                  and the engine activity log shows every load and unload.
                </p>
              </div>
            </Card>
            <Card>
              <div className="flex h-full flex-col gap-3">
                <span className="folio">Privacy</span>
                <h3 className="text-base font-medium">Footage never leaves</h3>
                <p className="text-sm leading-relaxed text-muted">
                  Original recordings are never overwritten or deleted without explicit
                  authorization, and media is never sent to external models without a user action.
                </p>
                <div className="mt-auto flex flex-wrap gap-2 pt-1">
                  <Badge tone="needs">Hosted AI not available</Badge>
                </div>
              </div>
            </Card>
          </div>
          <p className="text-sm leading-relaxed text-muted">
            Honest limits: local models are free but need a capable Mac and disk. MLX is Apple
            Silicon only; Windows falls back to CPU. The optional hosted provider is not available,
            so every AI path runs locally.
          </p>
        </Section>

        {/* -------------------------------------------------------- niches */}
        <Section
          id="niches"
          eyebrow="Multiple niches and languages"
          title="Built for games today; multi-niche is specified, not built."
          lede="The product vision covers trend qualification across niches, creator profiles and channel OAuth. That layer is not built yet, and this page says so rather than implying it."
        >
          <div className="grid gap-4 lg:grid-cols-3">
            <Card>
              <div className="flex h-full flex-col gap-3">
                <div className="flex items-center justify-between gap-3">
                  <span className="folio">Multi-niche</span>
                  <Badge tone="muted">Planned</Badge>
                </div>
                <p className="text-sm leading-relaxed text-muted">
                  Research is scoped to games today. Trend qualification across niches, creator
                  profiles and channel URL resolution are on the roadmap.
                </p>
              </div>
            </Card>
            <Card>
              <div className="flex h-full flex-col gap-3">
                <div className="flex items-center justify-between gap-3">
                  <span className="folio">Channels</span>
                  <Badge tone="muted">Not built</Badge>
                </div>
                <p className="text-sm leading-relaxed text-muted">
                  Channel OAuth, verified ownership and native analytics are specified. The account
                  returns no channels today; research reads public sources only.
                </p>
              </div>
            </Card>
            <Card>
              <div className="flex h-full flex-col gap-3">
                <div className="flex items-center justify-between gap-3">
                  <span className="folio">Languages</span>
                  <Badge tone="needs">Partial</Badge>
                </div>
                <p className="text-sm leading-relaxed text-muted">
                  English transcription is proven. Profiles support English, Urdu and Urdu-Latin,
                  with Arabic-script caption shaping. Other languages depend on the model you
                  install.
                </p>
              </div>
            </Card>
          </div>
        </Section>

        {/* ----------------------------------------------------- open source */}
        <Section
          id="open-source"
          eyebrow="Open source"
          title="Source you can read. Licence still to be chosen."
          lede="The code and this documentation live in the same repository. Dependencies are audited, and the optional voice add-on is kept outside the core."
        >
          <div className="grid gap-4 lg:grid-cols-3">
            <Card>
              <div className="flex h-full flex-col gap-3">
                <div className="flex items-center justify-between gap-3">
                  <span className="folio">Source</span>
                  <Badge tone="success">In the repo</Badge>
                </div>
                <p className="text-sm leading-relaxed text-muted">
                  Application, API, worker, desktop shell and docs are one tree, versioned together.
                </p>
              </div>
            </Card>
            <Card>
              <div className="flex h-full flex-col gap-3">
                <div className="flex items-center justify-between gap-3">
                  <span className="folio">Dependencies</span>
                  <Badge tone="success">Audited</Badge>
                </div>
                <p className="text-sm leading-relaxed text-muted">
                  No GPL or AGPL package in the core. The licence audit runs in CI and fails on a
                  violation.
                </p>
              </div>
            </Card>
            <Card>
              <div className="flex h-full flex-col gap-3">
                <div className="flex items-center justify-between gap-3">
                  <span className="folio">Project licence</span>
                  <Badge tone="needs">Pending</Badge>
                </div>
                <p className="text-sm leading-relaxed text-muted">
                  A formal open-source licence has not been chosen yet. Until it is, the code is not
                  formally open source. The optional GPL voice add-on is a separate install.
                </p>
              </div>
            </Card>
          </div>
        </Section>

        {/* --------------------------------------------------------- pricing */}
        <Section
          id="pricing"
          eyebrow="Pricing"
          title="The local core is free. Cloud is planned, not sold."
          lede="Everything that runs on your machine is free by design. Optional hosted services are hypotheses, not offerings — no billing is configured and no payment keys exist."
        >
          <div className="grid gap-4 lg:grid-cols-3">
            <Card>
              <div className="flex h-full flex-col gap-4">
                <div className="flex items-center justify-between gap-3">
                  <span className="folio">Local core</span>
                  <Badge tone="success">Available</Badge>
                </div>
                <p className="font-mono text-3xl font-semibold tracking-tight">Free</p>
                <p className="text-sm leading-relaxed text-muted">
                  Import, transcription, moment detection, captions, 9:16 render, export, creator
                  profiles and local model inference. No account required for local media.
                </p>
              </div>
            </Card>
            <Card>
              <div className="flex h-full flex-col gap-4">
                <div className="flex items-center justify-between gap-3">
                  <span className="folio">Creator Cloud</span>
                  <Badge tone="muted">Not yet available</Badge>
                </div>
                <p className="font-mono text-3xl font-semibold tracking-tight text-muted">
                  Planned
                </p>
                <p className="text-sm leading-relaxed text-muted">
                  Optional managed research, cross-device sync and optional managed inference.
                  Convenience, not access to local features. Billing is not configured.
                </p>
              </div>
            </Card>
            <Card>
              <div className="flex h-full flex-col gap-4">
                <div className="flex items-center justify-between gap-3">
                  <span className="folio">Studio</span>
                  <Badge tone="muted">Not yet available</Badge>
                </div>
                <p className="font-mono text-3xl font-semibold tracking-tight text-muted">
                  Planned
                </p>
                <p className="text-sm leading-relaxed text-muted">
                  Shared production queues, approvals, editorial workspaces, permissions and audit
                  history for teams.
                </p>
              </div>
            </Card>
          </div>
          <p className="text-sm leading-relaxed text-muted">
            These tiers are provisional hypotheses from the commercial review, not prices or
            offers. No tier can disable privacy, security or platform policy gates.
          </p>
        </Section>

        {/* ------------------------------------------------------- download */}
        <section id="download" className="flex scroll-mt-8 flex-col gap-8 py-16 sm:py-24">
          <div className="flex max-w-3xl flex-col gap-3">
            <Eyebrow>Downloads and requirements</Eyebrow>
            <h2 className="text-balance text-[clamp(1.5rem,3vw,2.25rem)] font-semibold leading-[1.05] tracking-[-0.02em]">
              {hasRelease ? `Download the app · v${manifest.version}` : "No public installer yet"}
            </h2>
            <p className="max-w-2xl text-pretty text-base leading-relaxed text-muted">
              {hasRelease
                ? "Real artifacts only. Anything not built or not uploaded is labelled as such."
                : "The installers are prepared by a release script and are not published yet. Build from source, or run the web app locally."}
            </p>
          </div>

          <div className="grid gap-4 lg:grid-cols-2">
            {downloads.map((d) => (
              <Card key={d.id}>
                <div className="flex h-full flex-col gap-4">
                  <div className="flex items-start justify-between gap-3">
                    <div>
                      <h3 className="text-base font-medium">{d.title}</h3>
                      <p className="mt-1 text-sm leading-relaxed text-muted">{d.body}</p>
                    </div>
                    <span className="folio shrink-0">{d.requirements}</span>
                  </div>
                  <div className="mt-auto flex flex-col gap-2">
                    {d.href ? (
                      <>
                        <a
                          href={d.href}
                          download
                          className="inline-flex items-center justify-center rounded-md bg-accent px-5 py-3 text-sm font-medium text-accent-ink transition duration-300 ease-out hover:bg-accent/92 active:scale-[0.98]"
                        >
                          Download {d.title}
                          {size(d.size) ? ` · ${size(d.size)}` : ""}
                        </a>
                        <span className="flex flex-wrap items-center gap-2">
                          {d.id === "mac" && <Badge tone="needs">Unsigned</Badge>}
                          {d.sha256 && (
                            <span className="break-all font-mono text-[10px] text-muted">
                              sha256 {d.sha256}
                            </span>
                          )}
                        </span>
                      </>
                    ) : (
                      <span className="inline-flex items-center justify-center rounded-md bg-surface-3 px-5 py-3 text-sm font-medium text-muted ring-surface">
                        {d.size ? "Not uploaded yet" : "Not built yet"}
                      </span>
                    )}
                  </div>
                </div>
              </Card>
            ))}

            <Card>
              <div className="flex h-full flex-col gap-4">
                <div className="flex items-start justify-between gap-3">
                  <div>
                    <h3 className="text-base font-medium">Web app</h3>
                    <p className="mt-1 text-sm leading-relaxed text-muted">
                      The full planner in a browser: Today, Create, Clips, Channels and Platform
                      Intelligence. The cloud deployment is not live yet; run it locally.
                    </p>
                  </div>
                  <span className="folio shrink-0">Any modern browser</span>
                </div>
                <div className="mt-auto flex flex-wrap gap-2">
                  <Link
                    href="/signin"
                    className="inline-flex items-center justify-center rounded-md px-5 py-3 text-sm font-medium text-text ring-surface transition duration-300 ease-out hover:bg-surface-2 active:scale-[0.98]"
                  >
                    Open the web app
                  </Link>
                  <Badge tone="muted">Cloud not deployed</Badge>
                </div>
              </div>
            </Card>

            <Card>
              <div className="flex h-full flex-col gap-4">
                <div className="flex items-start justify-between gap-3">
                  <div>
                    <h3 className="text-base font-medium">Build from source</h3>
                    <p className="mt-1 text-sm leading-relaxed text-muted">
                      Clone the repository and run the stack. The desktop shell builds with Tauri.
                    </p>
                  </div>
                  <span className="folio shrink-0">macOS 13+ · Docker · Node 20</span>
                </div>
                <div className="mt-auto flex flex-col gap-2">
                  <code className="rounded-md bg-surface-2 px-3 py-2 font-mono text-xs text-text ring-surface">
                    make up
                    <br />
                    make desktop
                  </code>
                </div>
              </div>
            </Card>
          </div>

          <p className="text-sm leading-relaxed text-muted">
            The macOS build is unsigned and not notarized: macOS will ask you to confirm the first
            open. A released build needs an Apple Developer certificate. The Windows installer is
            documented but not built. The desktop app carries the local engine; your footage never
            leaves the machine.
          </p>
        </section>

        {/* ------------------------------------------------------------ faq */}
        <Section
          id="faq"
          eyebrow="FAQ"
          title="Straight answers."
          lede="If something is not built, unavailable or unproven, it says so here."
        >
          <div className="flex flex-col gap-3">
            {FAQ.map((item) => (
              <details
                key={item.q}
                className="group rounded-md bg-surface ring-surface"
              >
                <summary className="flex cursor-pointer list-none items-center justify-between gap-4 px-5 py-4 text-sm font-medium transition duration-300 ease-out hover:bg-surface-2/60">
                  {item.q}
                  <span
                    aria-hidden
                    className="shrink-0 font-mono text-lg leading-none text-muted transition-transform duration-300 ease-out group-open:rotate-45"
                  >
                    +
                  </span>
                </summary>
                <div className="px-5 pb-5 text-sm leading-relaxed text-muted">
                  {item.a}
                </div>
              </details>
            ))}
          </div>
        </Section>

        {/* --------------------------------------------------------- footer */}
        <footer className="flex flex-col gap-4 border-t border-border py-10">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <span className="text-sm font-medium tracking-tight text-text">clipdesk</span>
            <nav className="flex flex-wrap items-center gap-2" aria-label="Footer">
              <Link
                href="/welcome"
                className="rounded-md px-3 py-1.5 text-xs text-muted transition hover:bg-surface-2 hover:text-text"
              >
                About the product
              </Link>
              <Link
                href="/signin"
                className="rounded-md px-3 py-1.5 text-xs text-muted transition hover:bg-surface-2 hover:text-text"
              >
                Sign in
              </Link>
              <Link
                href="/terms"
                className="rounded-md px-3 py-1.5 text-xs text-muted transition hover:bg-surface-2 hover:text-text"
              >
                Terms
              </Link>
              <Link
                href="/privacy"
                className="rounded-md px-3 py-1.5 text-xs text-muted transition hover:bg-surface-2 hover:text-text"
              >
                Privacy
              </Link>
            </nav>
          </div>
          <p className="font-mono text-xs leading-relaxed text-muted">
            local engine: built · cloud service: live · billing: not configured ·
            macos: unsigned · windows: not built
          </p>
        </footer>
      </div>
    </main>
  );
}
