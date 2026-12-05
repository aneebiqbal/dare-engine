# Clipdesk launch page — execution ledger

Persistent record for the 2027 launch experience at `/landing`. Updated after
each verified step: record → inspect → test → repair → next.

Started 2026-12-05. Nothing here is marked done from source alone; "verified"
means it was rendered in Chromium and looked at.

## 1. Verified facts the page may state

Checked on 2026-12-05 against the repository, `BUILD_STATE.md`,
`PROJECT_CONTEXT.md` and the public GitHub API.

| Fact | Value | Source |
| --- | --- | --- |
| Repository | public, `github.com/aneebiqbal/dare-engine`, homepage `clipdesk.bpulse.dev` | GitHub API, unauthenticated 200 |
| Licence | MIT, © 2026 Breakthrough Pulse | `LICENSE`, GitHub API |
| Stars / forks | 0 / 1 — **not displayed** (the page shows a count only at ≥ 25) | GitHub API |
| Issues | enabled. Discussions: disabled | GitHub API |
| Release | 0.1.0 macOS `.dmg` (Apple Silicon + Intel), **unsigned, not notarized** | `web/releases/manifest.json` |
| Windows | not built | `BUILD_STATE.md` |
| Hosted app | `clipdesk.bpulse.dev`, invite-only | `PROJECT_CONTEXT.md` |
| Contact address | none published — the page uses GitHub issues unless `NEXT_PUBLIC_CONTACT_EMAIL` is set | — |
| Community space | none — GitHub issues unless `NEXT_PUBLIC_COMMUNITY_URL` is set | — |

### Capability labels

| Capability | Label on the page | Why |
| --- | --- | --- |
| Research across public sources (YouTube Data API, StackExchange, GitHub, GDELT, RSS, SearXNG) | Available today | verified runs; keyless lanes verified with 0 keys |
| YouTube video discovery (query families, video reference store) | Available today — needs a free YouTube Data API key; metadata only, no downloads | `docs/architecture/youtube-discovery-engine.md` |
| Original idea invention (4–6 concepts, mechanism / twist / payoff, cited evidence, critic gates) | Available today | creative-intelligence build |
| Title + thumbnail directions (written concepts, no image generation) | Available today | `storytelling.py` |
| Complete scene-based scripts, claim check, production book PDF, teleprompter | Available today | journey screenshots in `docs/screens/cert` |
| Channel personas, questionnaire, versions, multi-channel | Available today | migrations 0097, channel wizard |
| Learning from creator feedback (approve / reject / reasons) | Available today — **not** from private analytics; YouTube OAuth is not enabled | `creative_signals`, no OAuth credentials |
| Local models (Ollama / MLX on a paired Mac) | Available today — Apple Silicon | measured on an M3 Max |
| Shorts: local transcription, moment detection, captions, 9:16 render | Preview | engine built and proven on test recordings, tuned on gameplay |
| Vertical reframing | Experimental | layout module exists, not certified |
| macOS desktop app | Preview (unsigned) | manifest |
| Windows, automatic publishing, thumbnail image generation | Planned / not built | — |

Measured, and safe to quote: first qualified idea ≈ 3.4 min and first complete
script ≈ 8.5 min on a 27B local model (M3 Max). Never quote views, CTR,
retention or growth.

Data handling, stated precisely: inference runs on the creator's own computer;
recordings and transcripts stay there; research sends search queries to the
sources the creator enables; a self-hosted install keeps its database on the
creator's machine, the hosted beta stores plans and scripts on the server.

## 2. Creative direction (one page)

**Concept — The Creator's Second Brain.** One thought travels the page: it
arrives as scattered fragments, becomes a Brain, and leaves as a script, a
timeline, a video and Shorts, then returns as learning.

**Identity.** Porcelain `#F5F2EA` and graphite `#151515` carry the page. Lime
`#D4FF45` is a highlighter: it marks the live thought and the primary action,
never body text on porcelain. Coral `#FF725E` and lavender `#B9A7FF` appear once
or twice per scene.

**Type.** Bricolage Grotesque (variable, OFL) for display at `wdth 88`;
Instrument Serif italic (OFL) for the one "human" word in a headline; Geist and
Geist Mono (already in the app) for reading and labels. Both display faces are
self-hosted from `web/app/landing/fonts/`.

**Motion.** No animation library. `web/components/landing/motion.tsx` is the
whole runtime (reveals, scroll progress written to `--p`, live regions, nav
tone, magnetic buttons, cursor variables); `brain-engine.ts` is a Canvas 2D
particle system shared by the hero, the capability network and the finale.
Tokens: `--dur-1..4` (160 / 420 / 820 / 1300 ms), `--ease-out`, `--ease-in-out`,
`--spring`, `--stagger` 55 ms. Scroll is always native; pinned scenes use
`position: sticky`.

**Why no GSAP / Three.js / Lenis.** Every planned scene is expressible as a
scroll-progress variable plus CSS, or as 2D particles. A 3D engine would add
hundreds of kilobytes before first paint for no narrative gain, and smooth-scroll
libraries fight the accessibility requirement for native scrolling.

## 3. Section ledger

Status: `stub` → `built` → `inspected` (screenshots viewed at desktop + mobile)
→ `repaired`.

| # | Section | File | Motion concept | Status |
| --- | --- | --- | --- | --- |
| — | Foundation: tokens, motion runtime, Brain engine | `landing.css`, `motion.tsx`, `brain-engine.ts` | — | inspected |
| — | Navigation + mobile menu | `nav.tsx` | tone follows the section underneath | built |
| 01 | Hero | `sections/hero.tsx` | 12 s loop: fragments → Brain → concept → script / timeline / Shorts | inspected |
| 02 | The creator problem | `sections/problem.tsx` | chaos organises on scroll | stub |
| 03 | Meet your creative brain | `sections/brain.tsx` | living network, seven capabilities | stub |
| 04 | Autonomous research | `sections/research.tsx` | references appear and cluster | stub |
| 05 | Original ideas | `sections/ideas.tsx` | invention lab: subject → premise | stub |
| 06 | It understands you | `sections/persona.tsx` | persona morphs between creator types | stub |
| 07 | Interactive demo | `sections/demo.tsx` | working walkthrough, labelled demo content | stub |
| 08 | Idea to script | `sections/script.tsx` | concept unfolds into a production document | stub |
| 09 | One video, more possibilities | `sections/shorts.tsx` | 16:9 timeline splits into 9:16 Shorts | stub |
| 10 | Continuous learning | `sections/learning.tsx` | feedback loop | stub |
| 11 | Local-first | `sections/local.tsx` | models running inside the machine | stub |
| 12 | Open source | `sections/open-source.tsx` | bold, collaborative | stub |
| 13 | For every kind of creator | `sections/creators.tsx` | gallery, one composition per creator | stub |
| 14 | Founder and mission | `sections/mission.tsx` | editorial letter | stub |
| 15 | Launch and community (`#get`) | `sections/launch.tsx` | install paths, signup, share | stub |
| 16 | FAQ | `sections/faq.tsx` | accessible accordion | stub |
| 17 | Final call to action | `sections/finale.tsx` | Brain becomes a finished video frame | stub |
| — | Footer | `sections/footer.tsx` | — | stub |

## 4. Infrastructure ledger

| Item | Status |
| --- | --- |
| Launch signup API (`POST /launch/signups`), validation, dedupe, rate limit, tests | pending |
| Anonymous aggregate click counter (`POST /launch/events`) | pending |
| SEO: metadata, JSON-LD, sitemap, robots | metadata + JSON-LD built; sitemap / robots pending |
| Open Graph and social images | pending |
| Launch film (web animation + rendered video) | pending |
| Launch kit (Product Hunt, Hacker News, Reddit, X, YouTube drafts) | pending |
| Screenshot matrix (7 viewports), performance and accessibility measurements | baseline captured in `docs/landing/screens/baseline` |

## 5. Known constraints

- Another session is committing to `main` in this checkout. Landing work only
  adds files under `web/app/landing`, `web/components/landing`,
  `web/public/landing`, `docs/landing`, `scripts/landing`, plus the signup
  module in `api/`.
- No image-generation tool is available in this environment: every illustration
  is original SVG, CSS or Canvas.
- No authorised demonstration footage exists in the repository (the fixtures
  are gameplay and a synthetic stand-in), so the Shorts scene is an original
  motion graphic and is labelled as an illustration.

## 6. Scope cut, 2026-12-05 (owner request: "too much")

The page was reduced from 17 mounted sections to 11, and from about 28 desktop
screens to about 23 (25,762 px → 20,868 px at 1440 × 900).

| Change | Detail |
| --- | --- |
| Unmounted (files kept in `sections/`, not rendered) | 04 Research, 06 Persona, 09 Shorts, 10 Learning, 13 Creators, 14 Mission |
| Sub-sections removed | Ideas: four-ingredient Venn. Local-first: seven-point highlights list. Launch: Windows and hosted-beta cards, share and community block. FAQ: 13 → 9 questions |
| Pinned scenes shortened | Problem 260 → 200 vh, Script 430 → 280 vh, Finale 230 → 180 vh |
| Navigation | How it works · Ideas · Demo · Open source · FAQ |

Mounted now: Hero, Problem, Brain, Ideas, Demo, Script, Local-first, Open
source, Launch (`#get`), FAQ, Finale, Footer. Inspected after the cut at
1440 × 900 and 390 × 844: no horizontal overflow, no console errors.

## 7. Verification, 2026-12-05 (production build)

Measured against `next build` + `next start` in an isolated copy of `web/`,
with the API running against a throwaway PostgreSQL database.

| Gate | Result | How |
| --- | --- | --- |
| Production build | passes; `/landing` prerendered static, 139 kB first-load JS, `s-maxage=3600` | `next build` |
| TypeScript | clean | `npx tsc --noEmit -p .` |
| Launch API tests | 53 passed | `pytest tests/unit/test_launch.py` on scratch DB `clipdesk_unit` |
| Signup through the web proxy | new 201, duplicate 200, invalid 422; row stored from the real form | curl + Playwright, `clipdesk_launch_e2e` |
| Click counter through the proxy | 204, counter incremented | curl |
| Seven-viewport matrix | 12 sections × 7 sizes: 0 px horizontal overflow, 0 console errors, 0 failed requests | `scripts/landing/matrix.py`; images in `screens/after/` |
| Mechanical layout audit | 0 clipped text, 0 dead in-page links, one `h1`, every image has alt text | `scripts/landing/audit.py` |
| Flows | demo runs and exposes five views and a shareable hash; FAQ operable by keyboard; signup validation and success | `scripts/landing/audit.py` |
| Reduced motion | all 60 reveal elements visible, hero parked on its resolved frame | same |
| Lighthouse mobile (3 runs) | Performance **87** / Accessibility 100 / Best practices 100 / SEO 100. FCP 1.5 s, LCP 4.1 s (simulated slow 4G; observed 0.1 s on localhost), TBT 20–60 ms, CLS 0.001 | Lighthouse 12.8, default mobile profile |
| Lighthouse desktop | Performance 100 / Accessibility 97 / Best practices 100 / SEO 100. LCP 0.8 s, TBT 0 ms, CLS 0.001 | `--preset=desktop` |
| Launch film | 43 s, 1920×1080 and 1080×1920, H.264 MP4 + VP9 WebM, 3.4–4.9 MB each, silent | `scripts/landing/render_film.py` |

### Targets not met, stated plainly

- **Mobile performance is 87, not 90.** The remaining cost is simulated LCP:
  three preloaded variable fonts (Geist 70 kB, Geist Mono 69 kB, Bricolage
  129 kB) on a 1.6 Mbps link. Using the 78 kB width-only cut of Bricolage would
  recover part of it, but changes letterforms and was not done without a
  visual check.
- **Desktop accessibility is 97.** Lighthouse samples the Script scene before
  it is scrolled, while its list items are still fading in (contrast 1.85:1 in
  that transitional state). They reach full contrast as the scene plays and
  under reduced motion.
- **Visual review is incomplete.** The hero, the film and the social images
  were inspected by eye. Each section builder inspected its own sections. The
  final integrated page after the scope cut was captured at all seven
  viewports and passed the mechanical checks, but those final images were not
  looked at: the image viewer in the working environment stopped responding.
  Someone should scroll the page once at desktop and phone width before launch.
- **No audio** on the film: no licensed track was available.
- **Lighthouse INP** is a field metric and was not measured; TBT is the lab proxy.

### Changes outside the landing folders

| File | Change | Why |
| --- | --- | --- |
| `web/app/layout.tsx` | import Geist from `geist/font/sans` and `geist/font/mono` instead of the package index | the index made every page preload 18 font files (~900 kB); payload 1,238 → 510 kB |
| `web/app/api/[...path]/route.ts` | return a null body for 204 / 205 / 304 | the proxy turned every upstream 204 into a 500 |
| `web/app/privacy/page.tsx` | launch-list paragraph | discloses what the signup stores |
| `api/app/main.py`, `api/app/config.py` | register the launch router; `launch_signup_enabled` | signup API |
| `contracts/openapi.yaml` | three new paths | contract test compares served routes |

### Before launch (owner)

1. Privacy/GRC sign-off for collecting email addresses; then apply migration
   `0099` and deploy. Nothing was deployed.
2. Rotate the access token embedded in this checkout's `origin` URL.
3. Upgrade Next.js: `npm ci` reports a security advisory for the pinned 15.1.6.
4. Set `NEXT_PUBLIC_SITE_URL`, and `NEXT_PUBLIC_CONTACT_EMAIL` /
   `NEXT_PUBLIC_COMMUNITY_URL` if they exist.
5. Decide whether the six unmounted sections (`research`, `persona`, `shorts`,
   `learning`, `creators`, `mission`) should be deleted or kept for later.
