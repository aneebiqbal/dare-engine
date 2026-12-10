import type { ReactNode } from "react";

/**
 * Editorial thumbnail *direction* — abstract frame art plus a short caption.
 * Never a text box pretending to be a YouTube still.
 */

function seedFrom(id: string, extra?: string | null): number {
  const s = `${id}:${extra ?? ""}`;
  let h = 2166136261;
  for (let i = 0; i < s.length; i++) {
    h ^= s.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return h >>> 0;
}

// The placeholder palette stays inside the app's own colours: graphite,
// porcelain, lime, coral. Lavender is reserved for the status vocabulary.
const BG = ["#151515", "#F5F2EA", "#FF725E"] as const;
const ACCENTS = ["#D4FF45", "#F5F2EA", "#151515", "#FF725E"] as const;

function FrameA({ bg, accent, ink }: { bg: string; accent: string; ink: string }) {
  return (
    <>
      <circle cx="268" cy="28" r="72" fill={accent} opacity={bg === "#151515" ? 1 : 0.85} />
      <rect x="18" y="118" width="120" height="8" rx="4" fill={accent} />
      <rect x="18" y="134" width="88" height="8" rx="4" fill={ink} opacity={0.35} />
      <path d="M18 42h140M18 58h96" stroke={ink} strokeWidth="5" strokeLinecap="round" opacity={0.9} />
      <rect x="152" y="38" width="148" height="96" rx="10" fill="none" stroke={ink} strokeWidth="3" />
      <circle cx="226" cy="86" r="22" fill="none" stroke={accent} strokeWidth="6" />
    </>
  );
}

function FrameB({ bg, accent, ink }: { bg: string; accent: string; ink: string }) {
  return (
    <>
      <rect x="0" y="0" width="160" height="180" fill={accent} opacity={bg === "#151515" ? 0.35 : 0.5} />
      <path d="M160 0v180" stroke={ink} strokeWidth="3" />
      <g stroke={ink} strokeWidth="4" strokeLinecap="round">
        <path d="M24 150v-20M40 150v-44M56 150v-28M72 150v-52M88 150v-16" />
      </g>
      <circle cx="248" cy="52" r="36" fill={accent} />
      <path d="M200 130h100M200 148h72" stroke={ink} strokeWidth="5" strokeLinecap="round" />
      <rect x="200" y="88" width="96" height="28" rx="6" fill={ink} opacity={0.2} />
    </>
  );
}

function FrameC({ bg, accent, ink }: { bg: string; accent: string; ink: string }) {
  return (
    <>
      <path d="M0 140h320v40H0z" fill={ink} opacity={0.92} />
      <rect x="28" y="32" width="96" height="96" rx="12" fill={accent} />
      <rect x="140" y="48" width="152" height="64" rx="8" fill="none" stroke={ink} strokeWidth="3" />
      <path d="M156 72h120M156 88h80" stroke={ink} strokeWidth="4" strokeLinecap="round" opacity={0.5} />
      <circle cx="286" cy="36" r="8" fill={accent} />
      <circle cx="304" cy="52" r="6" fill={ink} opacity={0.4} />
    </>
  );
}

function FrameD({ bg, accent, ink }: { bg: string; accent: string; ink: string }) {
  return (
    <>
      <path
        d="M0 0h320v180H0z"
        fill="none"
      />
      <path d="M12 168c40-80 120-100 180-60s80 20 116-48" fill="none" stroke={accent} strokeWidth="8" strokeLinecap="round" />
      <rect x="220" y="24" width="76" height="76" rx="38" fill={accent} opacity={0.9} />
      <path d="M24 48l48 32-48 32z" fill={ink} opacity={0.85} />
      <rect x="24" y="112" width="64" height="6" rx="3" fill={ink} opacity={0.25} />
    </>
  );
}

const FRAMES = [FrameA, FrameB, FrameC, FrameD];

export function ThumbnailConcept({
  ideaId,
  title,
  direction,
  compact,
}: {
  ideaId: string;
  title: string;
  /** Written thumbnail direction from the script — caption only, not the frame fill. */
  direction: string | null;
  compact?: boolean;
}) {
  const h = seedFrom(ideaId, direction ?? title);
  const bg = BG[h % BG.length];
  const accent = ACCENTS[(h >>> 3) % ACCENTS.length];
  const ink = bg === "#151515" || bg === "#FF725E" ? "#F5F2EA" : "#151515";
  // Unsigned shift: a seed above 2^31 made `h >> 5` negative, so FRAMES[-1]
  // was undefined and the whole thumbnail (and the card) crashed. The `??`
  // keeps the card alive even if the frame table is ever shortened.
  const Frame = FRAMES[(h >>> 5) % FRAMES.length] ?? FrameA;
  const caption = (direction || "No thumbnail direction has been written yet.").trim();
  const short =
    caption.length > 72 ? `${caption.slice(0, 69).trim()}…` : caption;

  return (
    <figure
      className={
        compact
          ? "flex flex-col gap-2"
          : "flex flex-col gap-3"
      }
    >
      <Pop>
        <svg
          viewBox="0 0 320 180"
          className={`w-full overflow-hidden rounded-[14px] border border-border ${compact ? "aspect-[16/10]" : "aspect-[16/10]"}`}
          role="img"
          aria-label={`Thumbnail direction for ${title}: ${caption}`}
          preserveAspectRatio="xMidYMid slice"
        >
          <rect width="320" height="180" fill={bg} />
          <Frame bg={bg} accent={accent} ink={ink} />
        </svg>
      </Pop>
      <figcaption className="flex flex-col gap-1">
        <span className="folio">Thumbnail direction</span>
        <p className={`leading-[1.45] text-muted ${compact ? "text-[0.75rem] line-clamp-2" : "text-[0.8125rem] line-clamp-3"}`}>
          {short}
        </p>
      </figcaption>
    </figure>
  );
}

function Pop({ children }: { children: ReactNode }) {
  return <div className="animate-pop">{children}</div>;
}