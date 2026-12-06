import type { ReactNode } from "react";
import { LINKS } from "../content";
import { Kinetic, Status, type StatusKind } from "../primitives";
import "./faq.css";

/* 16 — FAQ. Native <details>, so it works without JavaScript and with any input. */

const TODAY: { label: string; kind: StatusKind }[] = [
  { label: "Research across public sources", kind: "live" },
  { label: "YouTube video discovery (your own API key)", kind: "live" },
  { label: "Original idea invention with cited evidence", kind: "live" },
  { label: "Title and thumbnail directions (written)", kind: "live" },
  { label: "Complete scripts, claim check, production PDF, teleprompter", kind: "live" },
  { label: "Channel personas and multiple channels", kind: "live" },
  { label: "Learning from your feedback", kind: "live" },
  { label: "Local models on Apple Silicon", kind: "live" },
  { label: "Shorts: transcription, moments, captions, 9:16 render", kind: "preview" },
  { label: "macOS desktop app (unsigned)", kind: "preview" },
  { label: "Vertical reframing", kind: "experimental" },
  { label: "Windows, automatic publishing, thumbnail images", kind: "planned" },
];

type QA = { q: string; text: string; rich?: ReactNode; block?: boolean };

const FAQ: QA[] = [
  {
    q: "What is Clipdesk?",
    text: "An open-source creative brain for your channel. It learns what your channel is about, researches what is being made and asked, invents original video ideas, writes complete scripts and helps you turn recordings into Shorts. The AI models run on your own computer.",
  },
  {
    q: "How does autonomous research work?",
    text: "You give a channel some topics. Clipdesk plans search queries, gathers videos, questions and discussions from public sources (YouTube, StackExchange, GitHub, GDELT, RSS feeds and a self-hosted SearXNG search), then a local model clusters what it found into audience problems and opportunities. Every idea keeps links to the evidence behind it. Anything it cannot measure is shown as unavailable, not guessed.",
  },
  {
    q: "Do I need a YouTube API key?",
    text: "Not to start. The keyless sources work with zero keys. YouTube video discovery needs your own free YouTube Data API key from Google, which you add in setup. It reads public metadata only: titles, channels, durations and public counts. It never downloads videos.",
  },
  {
    q: "Is Clipdesk open source?",
    text: "Yes. The code is public on GitHub under the MIT licence, copyright 2026 Breakthrough Pulse. Bundled desktop components keep their own licences, and the optional voice-over add-on is GPL and off by default.",
    rich: (
      <>
        Yes. The code is public on <a href={LINKS.repo}>GitHub</a> under the <a href={LINKS.license}>MIT licence</a>,
        copyright 2026 Breakthrough Pulse. Bundled desktop components keep <a href={LINKS.licences}>their own licences</a>,
        and the optional voice-over add-on is GPL and off by default.
      </>
    ),
  },
  {
    q: "Is it free?",
    text: "The software is free. You bring the computer and, if you want video discovery, your own free API key. No paid plan exists today.",
  },
  {
    q: "Does it run locally?",
    text: "The models do: ideas, scripts and transcription are generated on your own computer through Ollama or MLX. Research is the part that reaches out: search queries go to the sources you enable. If you self-host, the database is on your machine too. The invite-only hosted beta stores plans and scripts on its server, while models still run on your paired Mac.",
  },
  {
    q: "What hardware do I need?",
    text: "For local AI: an Apple Silicon Mac with macOS 13 or later, plus Ollama with at least one model pulled. Larger models need more memory. Our measurements come from an M3 Max running a 27B model: about 3.4 minutes to the first qualified idea and about 8.5 minutes to a complete script. Running from source also needs Docker. There is no Windows build yet.",
  },
  {
    q: "Can I manage multiple channels?",
    text: "Yes. Each channel has its own persona, strategy, topics and creative memory, and they stay separate.",
  },
  {
    q: "Can it generate complete scripts?",
    text: "Yes. Scripts are scene-based: what to say, what to show, what to do, where the humour or twist lands and how to edit it. Factual sentences are checked against the gathered evidence, and you can export a production book as a PDF or record from the teleprompter.",
  },
  {
    q: "Can it create Shorts?",
    text: "In preview. The local engine transcribes a recording, detects moments, adds captions and renders 9:16 clips. It was built and proven on test recordings and tuned on gameplay, so expect rough edges elsewhere. Automatic vertical reframing is experimental.",
  },
  {
    q: "Does it guarantee views?",
    text: "No. Nothing can. Clipdesk helps you choose and make better videos; it does not predict or promise views, click-through, retention or growth, and it never invents those numbers.",
  },
  {
    q: "How is my data handled?",
    text: "Recordings and transcripts stay on your computer. Inference runs there. Research sends search queries to the sources you turn on. Clipdesk learns from the feedback you give it, such as approving or rejecting ideas, not from private analytics. The page counts button clicks in aggregate with no cookies or identifiers, and the launch list stores only your email address.",
  },
  {
    q: "What features are available today?",
    text: `Available today: ${TODAY.filter((t) => t.kind === "live").map((t) => t.label).join("; ")}. Preview: ${TODAY.filter((t) => t.kind === "preview").map((t) => t.label).join("; ")}. Experimental: ${TODAY.filter((t) => t.kind === "experimental").map((t) => t.label).join("; ")}. Planned: ${TODAY.filter((t) => t.kind === "planned").map((t) => t.label).join("; ")}.`,
    block: true,
    rich: (
      <ul className="cd-fq__today">
        {TODAY.map((t) => (
          <li key={t.label}>
            <span>{t.label}</span>
            <Status kind={t.kind} />
          </li>
        ))}
      </ul>
    ),
  },
];

const JSON_LD = {
  "@context": "https://schema.org",
  "@type": "FAQPage",
  mainEntity: FAQ.map((f) => ({
    "@type": "Question",
    name: f.q,
    acceptedAnswer: { "@type": "Answer", text: f.text },
  })),
};

export function Faq() {
  return (
    <section id="faq" className="cd-section cd-fq" data-tone="light" data-shot="16-faq">
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(JSON_LD) }} />
      <div className="cd-wrap cd-fq__grid">
        <header className="cd-fq__head">
          <p className="cd-index" data-reveal="fade">
            <span>16</span>
            <span>FAQ</span>
          </p>
          <Kinetic lines={[["Questions"], ["creators ", { text: "actually", serif: true }], ["ask."]]} />
          <p className="cd-body" data-reveal>
            Straight answers, including the setup you need and the parts that are not finished.
          </p>
          <a className="cd-link" href={LINKS.newIssue} target="_blank" rel="noopener" data-reveal data-track="faq_ask">
            Ask something else on GitHub
          </a>
        </header>

        <div className="cd-fq__list">
          {FAQ.map((f, i) => (
            <details key={f.q} className="cd-fq__item" data-reveal style={{ "--i": Math.min(i, 5) } as React.CSSProperties} open={i === 0}>
              <summary>
                <span className="cd-fq__n" aria-hidden="true">
                  {String(i + 1).padStart(2, "0")}
                </span>
                <h3>{f.q}</h3>
                <span className="cd-fq__plus" aria-hidden="true" />
              </summary>
              <div className="cd-fq__a">{f.block ? f.rich : <p>{f.rich ?? f.text}</p>}</div>
            </details>
          ))}
        </div>
      </div>
    </section>
  );
}
