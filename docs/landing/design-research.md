# Clipdesk launch page — design and motion research

Internal working document. Researched 2026-12-05 to pressure-test the direction recorded in `EXECUTION_LEDGER.md`.

## Coverage, stated honestly

- The reference board lists **92 references: 78 were fetched and read in this session, 14 were not** (blocked, JavaScript-only shells that returned no content, or seen only in search results). The status column marks each one: **F** = fetched, **S** = not fetched, from a search snippet or an empty shell.
- "Fetched" means the page text was retrieved and read. It does not mean the motion was watched: the fetch tool returns text, so **no animation on any reference was observed running**. Principles about motion come from case studies, engineering posts, award listings and page structure, not from viewing.
- Several studio sites (Active Theory, Resn, OFFF, DIA, FWA) are client-rendered and returned only a title. They are marked S.
- Weakest categories: FWA (no winner could be verified at all), CSS Design Awards Website of the Year (403), NYT and Bloomberg interactives (both blocked), Gen Z campaigns and kinetic typography (few primary sources). The Rive showcase page could not be reached and is not listed.
- Awwwards entries: every award claim below was read on the Awwwards page itself. Awwwards "Site of the Year" and "Site of the Month" lists were fetched on the same day.

## 1. Reference board

Category keys: RIV Rive · LIN Linear · FRA Framer · APL Apple · STR Stripe · VER Vercel · STU studio · AWW Awwwards winner · FWA · CSS CSS Design Awards · OFF OFFF · CRE creator tool · OSS open-source launch · EDI interactive editorial · GEN Gen Z campaign · KIN kinetic type · CIN cinematic product demo · TOOL motion tooling.

| # | Reference | URL | Cat. | Transferable principle | St. |
| --- | --- | --- | --- | --- | --- |
| 1 | Rive home | https://rive.app | RIV | Let the visitor operate the product in the page (a compiler that runs as you type); a demo outranks a description. | F |
| 2 | Rive as a Lottie alternative | https://rive.app/blog/rive-as-a-lottie-alternative | RIV | Put interaction states inside the asset so they are designed once, not re-coded per page. | F |
| 3 | Rive × Spotify Wrapped 2025 (vendor post) | https://rive.app/blog/spotify-used-rive-for-spotify-wrapped-2025 | RIV / GEN | Fix the choreography, vary the content: one motion template bound to changing data. | F |
| 4 | Rive web runtime docs | https://rive.app/docs/runtimes/web/web-js | RIV | Ship the smallest renderer that covers what was actually authored. | F |
| 5 | Linear home | https://linear.app | LIN | Mock UI uses specific, believable sample data (a ticket ID, a named scenario) so it reads as a real product. | F |
| 6 | Linear: behind the latest design refresh | https://linear.app/now/behind-the-latest-design-refresh | LIN | "Don't compete for attention you haven't earned": one focal element, everything else recedes. | F |
| 7 | Builder.io: Linear-style staggered hero text | https://www.builder.io/blog/stagger-text-animation-tailwind | LIN / KIN | Stagger by CSS variable, not by JavaScript timers. | S |
| 8 | Framer home | https://www.framer.com | FRA | Pair every prompt with its visible result: input and output in one frame. | F |
| 9 | Apple MacBook Air | https://www.apple.com/macbook-air/ | APL / CIN | A long page earns its length with a "Get the highlights" digest first, proof second, values last. | F |
| 10 | Apple AirPods Pro | https://www.apple.com/airpods-pro/ | APL / CIN | One short, human headline per section; the film is offered as a link, never forced. | F |
| 11 | Apple MacBook Pro | https://www.apple.com/macbook-pro/ | APL | Lead each claim with one bold number, not a paragraph. | F |
| 12 | WebKit: Responsive Design for Motion (Apple.com examples) | https://webkit.org/blog/7551/responsive-design-for-motion/ | APL | Reduced motion removes the specific triggers (scaling, multi-speed scroll, peripheral drift), not all motion. | F |
| 13 | Stripe Press | https://stripe.press/ | STR | Treat a marketing page as an instrument: keyboard shortcuts, a persistent player. | F |
| 14 | Stripe Sessions | https://stripesessions.com/ | STR | Under a strong identity, the structure stays plain: why, who, when, price, FAQ. | F |
| 15 | Stripe: Connect front-end experience | https://stripe.com/blog/connect-front-end-experience | STR | Escalate tools only when needed: CSS, then Web Animations API, then rAF; most motion under 500 ms. | F |
| 16 | Stripe.dev case study | https://awwwards.com/case-study-stripe-dot-dev.html | STR | Put the wit at the edges (an endless footer, a hidden terminal), never in the core message. | F |
| 17 | Stripe: designing an interactive globe | https://stripe.com/blog/globe | STR | Generate geometry from data you already have. | S |
| 18 | Vercel Ship 26 | https://vercel.com/ship | VER | A launch page leads with what was announced, as scannable cards. | F |
| 19 | Next.js Conf 2025 | https://nextjs.org/conf | VER | Design the post-launch state: the page becomes an archive. | F |
| 20 | Vercel: building an interactive WebGL experience | https://vercel.com/blog/building-an-interactive-webgl-experience-in-next-js | VER | Measure delivered frame rate and adapt quality; do not guess from the device. | F |
| 21 | Lusion | https://lusion.co | STU | One sentence says what you make; the work does the rest. | F |
| 22 | Lusion v3 (Awwwards SOTD 2 Oct 2023; listed Site of the Year 2023) | https://www.awwwards.com/sites/lusion-v3 | STU / AWW | A portfolio can show its thinking, not only results. | F |
| 23 | Oryzo AI by Lusion (SOTD 13 Apr 2026; SOTM Apr 2026) | https://www.awwwards.com/sites/oryzo-ai | STU / AWW / CIN | Cinematic treatment of an ordinary object (a cork coaster): craft makes the mundane desirable. | F |
| 24 | Lusion 2019 case study | https://awwwards.com/case-study-for-lusion-by-lusion-winner-of-site-of-the-month-may.html | STU | "You don't need to do everything real-time": precompute what never changes. | F |
| 25 | Active Theory | https://activetheory.net | STU | (JS shell; nothing readable.) | S |
| 26 | Santioni Spirits by Active Theory (SOTD 5 Oct 2026; SOTM Oct 2026) | https://www.awwwards.com/sites/santioni-spirits | STU / AWW | One art style (comic book) held through every screen beats many effects. | F |
| 27 | Active Theory: Halo 5 visualizer write-up | https://medium.com/@activetheory/xbox-halo-5-guardians-visualizer-5b9afcb542f1 | STU | Keep text in the DOM above the canvas so it stays sharp and selectable. | S |
| 28 | Immersive Garden | https://immersive-g.com | STU | State the ambition in one line and let categories of work prove range. | F |
| 29 | Immersive Garden website case study | https://www.awwwards.com/case-study-immersive-gardens-new-website.html | STU | Budget GPU memory first; compress and stage loading before adding detail. | F |
| 30 | Cartier Watches & Wonders 2025 (SOTD 18 Aug 2025; SOTM Aug 2025) | https://www.awwwards.com/sites/cartier-watches-wonders-2025 | STU / AWW | Each chapter is its own "universe", but the interface stays constant. | F |
| 31 | darkroom.engineering | https://darkroom.engineering | STU | "Fast, accessible, visually rich" as a single promise, not a trade-off. | F |
| 32 | Lenis | https://github.com/darkroomengineering/lenis | STU / TOOL | Smooth scroll is only acceptable when it wraps native scroll (sticky, anchors, reduced motion intact). | F |
| 33 | Locomotive | https://locomotive.ca | STU | A studio can say no to frameworks and still lead on craft. | F |
| 34 | Locomotive Scroll v5 | https://github.com/locomotivemtl/locomotive-scroll | STU / TOOL | Two observers, one for triggers and one for animation; parallax off on touch. | F |
| 35 | Resn | https://resn.co.nz | STU | (JS shell; nothing readable.) | S |
| 36 | Zentry by Resn (SOTD 28 Aug 2024; SOTM Aug 2024) | https://www.awwwards.com/sites/zentry | STU / AWW | Colour changes mark chapter changes in a long scroll (from listing tags only). | F |
| 37 | Navigate by Resn (SOTD 16 Apr 2025; SOTM Apr 2025) | https://www.awwwards.com/sites/navigate | STU / AWW | Data visualisation can be the illustration style (from listing tags only). | F |
| 38 | The Line Studio | https://thelinestudio.com/ | STU / KIN | A recurring craft motif ("24 fps", slash separators) ties typography to the trade. | F |
| 39 | The Line Studio (SOTD 5 Nov 2024; SOTM Nov 2024) | https://www.awwwards.com/sites/thelinestudio-com | AWW | Typography and showreel carry the page; copy stays sparse. | F |
| 40 | Awwwards Sites of the Year | https://www.awwwards.com/websites/sites_of_the_year/ | AWW | The winners are almost all single-idea sites. | F |
| 41 | Awwwards Sites of the Month | https://www.awwwards.com/websites/sites_of_the_month/ | AWW | 2025–26 winners mix WebGL spectacles with CSS-led storytelling sites. | F |
| 42 | Igloo Inc (SOTD 23 Jul 2024; listed Site of the Year 2024) | https://www.awwwards.com/sites/igloo-inc | AWW | Keep per-frame work off the DOM (text scramble done in a shader to avoid style recalculation). | F |
| 43 | Igloo Inc case study | https://awwwards.com/igloo-inc-case-study.html | AWW | Build art and code together in the browser so performance is measured continuously. | F |
| 44 | Lando Norris (SOTD 17 Nov 2025; listed Site of the Year 2025) | https://www.awwwards.com/sites/lando-norris | AWW / GEN | Its listed palette is `#D2FF00` on `#111112`: lime on near-black is now a recognised signature. | F |
| 45 | Messenger by abeto (SOTD 10 Nov 2025; listed Site of the Year 2025) | https://www.awwwards.com/sites/messenger | AWW | A tiny playable world with one sentence of copy. | F |
| 46 | Opal Tadpole (SOTD 11 Jan 2024; listed Site of the Year 2024) | https://www.awwwards.com/sites/opal-tadpole | AWW / CIN | A single-page product story built on photography and micro-interactions, not spectacle. | F |
| 47 | Anime.js site (SOTD 6 May 2025; SOTM May 2025) | https://www.awwwards.com/sites/anime-js | AWW / TOOL | A tool's own page is its best demo. | F |
| 48 | Dropbox Brand (SOTD 12 Feb 2025; SOTM Feb 2025) | https://www.awwwards.com/sites/dropbox-brand | AWW / GEN | "Interactive play and artful detail": guidelines become a toy. | F |
| 49 | Dropbox Brand site | https://brand.dropbox.com/ | GEN | Motion is a named brand chapter next to colour and type. | F |
| 50 | Shopify "The Renaissance Edition" (SOTD 9 Feb 2026; SOTM Feb 2026) | https://www.awwwards.com/sites/the-renaissance-edition | AWW | 150+ updates held together by one frame; a long feature list needs one metaphor. | F |
| 51 | Terminal Industries (SOTD 3 Sep 2025; SOTM Sep 2025) | https://www.awwwards.com/sites/terminal-industries | AWW | Tagged CSS and Vue.js: scroll storytelling wins without a 3D engine. | F |
| 52 | Bruno's Portfolio (SOTD 21 Jan 2026; SOTM Jan 2026) | https://www.awwwards.com/sites/brunos-portfolio | AWW | Animation scored 8.60 and accessibility 6.60: spectacle and access rarely arrive together. | F |
| 53 | iyO case study | https://www.awwwards.com/iyo-case-study-selling-the-worlds-first-audio-computer.html | AWW / CIN | Particles morph between states instead of crossfading; count and pixel ratio scale to the device. | F |
| 54 | FWA | https://thefwa.com/ | FWA | (Winners did not load; no FWA winner verified.) | S |
| 55 | CSS Design Awards, Website of the Day list | https://www.cssdesignawards.com/ | CSS | Daily winners are dominated by portfolios and single-campaign sites. | F |
| 56 | CSSDA Website of the Month, Nov 2026 nominees | https://www.cssdesignawards.com/blog/website-of-the-month-2026-november/440/ | CSS | Nine nominees, no winner yet announced on the page. | F |
| 57 | CSSDA Website of the Year | https://www.cssdesignawards.com/woty | CSS | (403.) | S |
| 58 | OFFF Barcelona 2026 main titles by Laundry | https://www.stashmedia.tv/scale-spectacle-offf-barcelona-2026-main-titles-celebrate-rebellious-dna/ | OFF / KIN | The arc is the creative process itself: anticipation, making, celebration. | F |
| 59 | OFFF 2026 identity "Cultured" by Uncommon | https://www.itsnicethat.com/articles/uncommon-offf-barcelona-graphic-design-project-070526 | OFF | An identity "literally built from" its community. | F |
| 60 | OFFF Barcelona | https://offf.barcelona | OFF | (JS shell.) | S |
| 61 | Creative Boom on OFFF 2026 | https://www.creativeboom.com/news/offf-barcelona-returns-for-its-26th-year-with-a-stellar-line-up-celebrating-creativity-art-and-design | OFF | Festival as a community act, not a line-up. | S |
| 62 | Descript | https://www.descript.com | CRE | The whole workflow as five verbs: Record, Edit, Refine, Share, Multiply. | F |
| 63 | Opus Clip | https://www.opus.pro | CRE | Anti-pattern: repeated testimonials and inconsistent figures weaken proof. | F |
| 64 | Riverside | https://riverside.com | CRE | Show the finished bundle ("Your episode's ready"), not the tool. | F |
| 65 | Captions | https://www.captions.ai | CRE | "Same video, three editing styles": one input, several visible outputs. | F |
| 66 | Runway | https://runway.com/ | CRE | Separate audiences get separate doors early. | F |
| 67 | CapCut | https://www.capcut.com | CRE | Three steps from idea to timeline to finish. | F |
| 68 | Notion AI | https://www.notion.com/product/ai | CRE | A small looping character gives the AI a presence without anthropomorphic copy. | F |
| 69 | Screen Studio | https://www.screen.studio | CRE / CIN | The camera explains: zoom to where the action is. | F |
| 70 | Raycast | https://www.raycast.com | CRE / OSS | System requirements sit directly under the download button. | F |
| 71 | Supabase Launch Week 16 | https://supabase.com/launch-week | OSS | "Claim your card": a launch is something visitors take part in. | F |
| 72 | Supabase: constellation with R3F (Launch Week 8) | https://supabase.com/blog/interactive-constellation-threejs-react-three-fiber | OSS | Sign-ups become the visual. | F |
| 73 | Cal.com | https://cal.com | OSS | Anti-pattern: the page never says "open source". | F |
| 74 | PostHog home | https://posthog.com | OSS | You compete with "cat videos and TikTok", not other tools (from the handbook, next row). | F |
| 75 | PostHog brand philosophy | https://posthog.com/handbook/brand/philosophy | OSS | Humour must be real: "if it's not actually funny ... it's not good enough". | F |
| 76 | Zed | https://zed.dev | OSS | "Open source." belongs in the H1. | F |
| 77 | Ollama | https://ollama.com | OSS | The shortest page in the set: headline, one action, three numbers. | F |
| 78 | LM Studio | https://lmstudio.ai | OSS | Local is said plainly ("never leaves your device") and the runtime is named. | F |
| 79 | Tauri | https://tauri.app | OSS | One hard number per claim ("as small as 600 KB"). | F |
| 80 | Bun | https://bun.sh | OSS | Install command in the hero and again at the end; benchmarks carry method and a reproduction link. | F |
| 81 | The Pudding | https://pudding.cool | EDI | Take a small question seriously and let the reader play with the answer. | F |
| 82 | The Pudding: scrollytelling with `position: sticky` | https://pudding.cool/process/scrollytelling-sticky/ | EDI | Sticky in CSS, triggers in a tiny observer: "less bugs, less maintenance". | F |
| 83 | The Pudding: six scrollytelling libraries | https://pudding.cool/process/how-to-implement-scrollytelling | EDI | Rolling your own gives control but owns the performance work. | F |
| 84 | Scrollama | https://github.com/russellsamora/scrollama | EDI / TOOL | IntersectionObserver instead of scroll events. | F |
| 85 | NRK scroll-driven animations case study | https://developer.chrome.com/blog/nrk-casestudy | EDI / KIN | Native scroll timelines as enhancement, a progress variable as fallback; nothing essential hidden mid-scrub. | F |
| 86 | Bloomberg, 2025 in graphics | https://www.bloomberg.com/graphics/2025-in-graphics/ | EDI | (403.) | S |
| 87 | Storybench: NYT journalists on scrollytelling | https://www.storybench.org/scrollytelling-innovation-new-york-times-journalists-on-climate-change-visualization-and-intense-teamwork/ | EDI | (Search snippet only; nytimes.com is blocked for fetching.) | S |
| 88 | Spotify 2025 Wrapped | https://newsroom.spotify.com/2025-12-03/2025-wrapped-user-experience/ | GEN | Every data story ends in a share card. | F |
| 89 | Fast Company on Spotify's 2025 look | https://www.fastcompany.com/91540262/spotify-your-party-of-the-years-app-experience | GEN | A scrapbook warmth answered criticism of an "AI-centric" year (snippet). | S |
| 90 | Starface, Webby write-up | https://someoddpilot.com/perspectives/webby-awards-starface/ | GEN | A site Gen Z "want to spend time on" (snippet). | S |
| 91 | DIA Studio | https://www.dia.studio/ | KIN | (Returned one line of text.) | S |
| 92 | Pangram Pangram Foundry | https://pangrampangram.com | KIN | Show type in use, not in specimen. | F |

## 2. How the motion is actually built

**Confirmed** = stated by the makers in a case study, engineering post, repository or docs. **Listed** = the Awwwards listing tags it. **Inferred** = my reading; no source.

| Reference | What could be established | Basis |
| --- | --- | --- |
| Igloo Inc | Three.js, three-mesh-bvh, Svelte, GSAP, Vite. The interface is drawn in WebGL; text scrambles shift an SDF texture offset to avoid style recalculation. A custom exporter turns VDB volume data into particle data. | Confirmed: [case study](https://awwwards.com/igloo-inc-case-study.html) |
| iyO | Webflow plus a TypeScript layer; Three.js GPGPU field of up to 1.6 million particles morphing between text states; GSAP; Lenis; `@unseenco/taxi` page transitions. Particle count drops on older phones; lower pixel ratio cut shader work by about 44%. | Confirmed: [case study](https://www.awwwards.com/iyo-case-study-selling-the-worlds-first-audio-computer.html) |
| Immersive Garden site | three.js, Nuxt, GSAP for animation, Lenis for scroll, KTX texture compression, channel-packed textures. | Confirmed: [case study](https://www.awwwards.com/case-study-immersive-gardens-new-website.html) |
| Lusion (2019 site) | three.js, TweenLite, cloth simulation baked in Houdini into a ~220 KB buffer and blended at runtime. | Confirmed: [case study](https://awwwards.com/case-study-for-lusion-by-lusion-winner-of-site-of-the-month-may.html). Lusion v3: no write-up found. |
| Oryzo AI | WebGL, GSAP, Three.js. | Listed: [Awwwards](https://www.awwwards.com/sites/oryzo-ai) |
| Lando Norris | WebGL, GSAP, Webflow. | Listed: [Awwwards](https://www.awwwards.com/sites/lando-norris) |
| Bruno's Portfolio | WebGL, GSAP, Three.js. | Listed: [Awwwards](https://www.awwwards.com/sites/brunos-portfolio) |
| Terminal Industries | CSS, Vue.js, Vercel; no WebGL tag. | Listed: [Awwwards](https://www.awwwards.com/sites/terminal-industries) |
| Next.js Conf prism | react-three-fiber, drei, react-postprocessing; instanced meshes; light streaks as PNGs positioned by the browser; drei `PerformanceMonitor` raises or lowers quality from measured FPS. | Confirmed: [Vercel blog](https://vercel.com/blog/building-an-interactive-webgl-experience-in-next-js) |
| Supabase Launch Week 8 | React Three Fiber in Next.js; each particle follows sine and cosine paths; `dpr={[1, 2]}`; memoised geometry. | Confirmed: [Supabase blog](https://supabase.com/blog/interactive-constellation-threejs-react-three-fiber) |
| Stripe Connect | DOM cubes animated with `requestAnimationFrame`; Web Animations API for sequences; IntersectionObserver to start when visible; decorative motion off under `prefers-reduced-motion`. | Confirmed: [Stripe blog](https://stripe.com/blog/connect-front-end-experience) |
| Stripe.dev | Next.js; a `<canvas>` footer redrawn on each scroll event; xterm.js terminal. | Confirmed: [case study](https://awwwards.com/case-study-stripe-dot-dev.html) |
| NRK | CSS `view()` timelines for fades, `ViewTimeline` in JavaScript for per-letter titles; `@supports` fallback driven by a `--fallback-progress` variable updated in rAF. Measured about 1 ms per task in JavaScript against about 0.16 ms scroll-driven, at 6x CPU slowdown. | Confirmed: [Chrome for Developers](https://developer.chrome.com/blog/nrk-casestudy) |
| The Pudding | `position: sticky` for the pinned graphic; a small observer (enter-view, later Scrollama) for step triggers. | Confirmed: [article](https://pudding.cool/process/scrollytelling-sticky/), [Scrollama](https://github.com/russellsamora/scrollama) |
| Locomotive Scroll v5 | Built on Lenis; dual IntersectionObservers; parallax disabled on touch. | Confirmed: [repository](https://github.com/locomotivemtl/locomotive-scroll) |
| Spotify Wrapped 2025 | Final animation built in Rive and driven by user data through data binding. | Vendor-confirmed: [Rive blog](https://rive.app/blog/spotify-used-rive-for-spotify-wrapped-2025); not corroborated by Spotify in anything fetched. |
| Active Theory | In-house Hydra framework with its own 3D engine. | Search snippets of Active Theory's Medium posts only (Medium returned 403). |
| Apple product pages | Third-party tutorials describe scroll-indexed image sequences drawn to canvas. Apple has not documented this. WebKit does confirm Apple.com disables scaling and background video under reduced motion. | Inferred, except the [WebKit post](https://webkit.org/blog/7551/responsive-design-for-motion/) |
| Linear, Framer, Rive home pages | Nothing established. | Not found |

**Lottie versus Rive.** Rive's own figures claim files 10 to 15 times smaller than Lottie JSON and built-in state machines ([Rive](https://rive.app/blog/rive-as-a-lottie-alternative)); these are vendor claims without an independent benchmark. dotLottie now has state machines and theming too, on a ThorVG WASM renderer ([dotlottie-web](https://github.com/LottieFiles/dotlottie-web)). Both add a WASM runtime, which matters more to this page than file size does.

## 3. Motion-library landscape

Sizes are minified and gzipped for the **whole package entry**, measured on 2026-12-05 with the bundlejs API (`https://deno.bundlejs.com/?q=<package>`); tree-shaken use is smaller. Where the maker states a different figure it is given too.

| Library | Size | Licence | Best use | Risk |
| --- | --- | --- | --- | --- |
| GSAP 3.15 | core 28 kB; ScrollTrigger 18.3 kB | Free "no charge" licence owned by Webflow, commercial use and all plugins included; not open source ([licence](https://gsap.com/licensing/)) | Timelines, pinning, SplitText | Licence bars use in tools competing with Webflow's animation builder and can be terminated; a point to check for an MIT project |
| Motion 15 (formerly Framer Motion) | 73 kB whole package; mini `animate()` stated as 3.2 kb ([docs](https://motion.dev/docs/quick-start)) | MIT ([repo](https://github.com/motiondivision/motion)) | React layout and gesture animation | Premium features and AI tooling sit behind Motion+ |
| Rive `@rive-app/canvas` 2.57 | `rive.wasm` 2.38 MB and `rive.js` 722 kB uncompressed in the npm package ([jsDelivr file list](https://data.jsdelivr.com/v1/packages/npm/@rive-app/canvas@2.57.1?structure=flat)); transfer size not measured | MIT per the npm registry entry | Designer-authored interactive characters | Heaviest runtime here; needs editor-made assets |
| lottie-web 5.13 / dotlottie-web 0.83 | 79.4 kB / 31.5 kB plus WASM | dotlottie-web MIT ([repo](https://github.com/LottieFiles/dotlottie-web)); lottie-web not checked | After Effects exports | Playback only unless dotLottie v2 state machines are used |
| Three.js 0.187 / React Three Fiber 9.8 | 192 kB / 256 kB | Not checked this session | Real 3D | Size before first paint; GPU variance |
| OGL 1.0 | 39.2 kB whole; maker states 29 kb, core 8 kb | Unlicense ([repo](https://github.com/oframe/ogl)) | A single shader or particle field | You write the shaders |
| Lenis 1.3 | 6.29 kB | MIT ([repo](https://github.com/darkroomengineering/lenis)) | Syncing scroll with WebGL | Safari capped at 60 fps; no CSS scroll-snap; stops over iframes |
| Theatre.js core 0.7 | 35.5 kB | Core Apache, studio AGPL ([repo](https://github.com/theatre-js/theatre)) | Hand-keyed sequences | README says development moved to a private repository |
| anime.js | 47.9 kB whole; engine module 3.58 KB ([site](https://animejs.com)) | MIT ([repo](https://github.com/juliangarnier/anime)) | Modular timelines, scroll observer | The brief says v4; the repository and npm now resolve to **v5** with breaking changes |
| Native CSS scroll-driven animations | 0 | Platform | Scroll-scrubbed transform and opacity | New in Firefox; needs `@supports` fallback |
| View Transitions (same document) | 0 | Platform | State-to-state morphs | Firefox lacks transition types |

**Agent skills for motion.** [greensock/gsap-skills](https://github.com/greensock/gsap-skills) (official, MIT, eight skills; its page has no reduced-motion guidance); [LottieFiles/motion-design-skill](https://github.com/lottiefiles/motion-design-skill) (MIT, library-agnostic timing and easing tables); [Motion AI Kit](https://motion.dev/docs/ai-kit) (a `/motion` skill and MCP server, partly paid, can emit CSS `linear()` springs that need no runtime). Several community skills appeared in search listings only and were not reviewed.

### Verdict on zero libraries

**It is the right call.** The references with a comparable job (Terminal Industries, The Pudding, NRK, Stripe Connect) show no sign of a 3D engine, and the references that used GSAP, Three.js and Lenis together were selling spectacle. A 180-particle Canvas 2D Brain does not need 192 kB of Three.js, and Lenis exists to sync scroll with WebGL, which this page does not have. Native scrolling with `position: sticky` is exactly The Pudding's long-standing recommendation.

**Three places where something else would look visibly better:**

1. **Scrubbed scenes: native scroll timelines.** `motion.tsx` reads layout and writes `--p` on the main thread each frame, which restyles the whole scene subtree. `animation-timeline: view()` and `scroll()` run transform and opacity off the main thread ([Chrome docs](https://developer.chrome.com/docs/css-ui/scroll-driven-animations)). They became Baseline Newly available in October 2026: Chrome 115, Edge 115, Safari 26, Firefox 159 ([web.dev](https://web.dev/blog/web-platform-10-2026), [MDN](https://developer.mozilla.org/en-US/docs/Web/CSS/Reference/Properties/animation-timeline)). Use NRK's pattern: native inside `@supports (animation-timeline: view())`, `--p` as the fallback. `data-step` changes still need the observer. The caniuse table for this feature did not load, and Firefox support for `animation-range` was not confirmed, so test that property specifically.
2. **State morphs: same-document View Transitions.** Persona switching, demo steps and the idea card becoming a script are element-to-element morphs that CSS transitions fake poorly. `document.startViewTransition()` is supported in Chrome 111, Safari 18 and Firefox 144, 93.33% global ([caniuse](https://caniuse.com/view-transitions)); Firefox omits transition types ([Chrome blog](https://developer.chrome.com/blog/view-transitions-in-2025)). Without support the state simply changes.
3. **Only if the Brain must get denser: OGL.** Canvas 2D is right for hundreds of particles with links. If the art direction later wants thousands with glow, a single OGL program is the proportionate step, not Three.js. Not recommended now.

GSAP SplitText is the one library feature the page might miss, for responsive per-line reveals; splitting words by hand, as the hero does, covers it.

## 4. Typography check

- **Bricolage Grotesque**: SIL Open Font License 1.1, by Mathieu Triay; variable on weight, width and optical size ([repository](https://github.com/ateliertriay/bricolage)).
- **Instrument Serif**: SIL Open Font License 1.1, designed by Rodrigo Fuenzalida for Instrument; a condensed display serif "designed for large sizes" ([repository](https://github.com/Instrument/instrument-serif)).
- Both OFL texts are already stored beside the self-hosted files in `web/app/landing/fonts/`, which is what an MIT repository redistributing the fonts needs.

| Alternative | Licence | Verdict |
| --- | --- | --- |
| Fraunces | OFL 1.1 ([repo](https://github.com/undercasetype/Fraunces)) | Strongest rival for the italic word, with `SOFT` and `WONK` axes. Loses: its soft, nostalgic voice competes with Bricolage instead of contrasting with it. |
| Geist Serif (with Geist Sans) | OFL 1.1 ([repo](https://github.com/vercel/geist-font)) | Wins on economy, since Geist is already in the app. Loses on character: the page would read as a Vercel template. |
| Space Grotesk | OFL 1.1 ([repo](https://github.com/floriankarsten/space-grotesk)) | Loses: optimised for "non-display sizes" and very widely used. |
| Unbounded | OFL 1.1 ([repo](https://github.com/googlefonts/unbounded)) | Loses: wide and rounded, strongly tied to its Polkadot origin; no width axis for tight headlines. |
| Familjen Grotesk | OFL 1.1 ([repo](https://github.com/Familjen-Sthlm/Familjen-Grotesk)) | Loses: calmer and narrower in range than Bricolage; no optical-size axis found. |

Considered and set aside without a verdict: Cabinet Grotesk and Clash Display (Fontshare; the licence page did not load, so redistribution in a public repository is unverified) and Neue Montreal (Pangram Pangram; commercial licences "start at $40", so unsuitable for an open repository). **The current pairing stands.** One check: confirm the self-hosted Bricolage file carries the optical-size axis, and set it high for headlines.

## 5. Twelve recommendations, in priority order

1. **Add a highlights strip and a visible install path directly under the hero.** Apple opens long pages with "Get the highlights" (9, 10), and Bun, Zed and Ollama put the action in the first screen (80, 76, 77); `#get` is currently section 15 of 17.
2. **Set a motion budget: four pinned or scrubbed scenes (Problem, Idea to script, Shorts, Finale), one-shot reveals everywhere else.** "Don't compete for attention you haven't earned" (6); most Stripe motion is under 500 ms (15).
3. **Carry one example idea through the whole page.** The hero's concept should be the idea researched in section 4, scripted in 8 and cut in 9, as Linear's sample data and Captions' "same video, three styles" do (5, 65), and as Wrapped fixes choreography while varying content (3).
4. **Shorten the hero headline entrance and prove it is LCP-safe.** Words currently take 1300 ms from a fully clipped start; web.dev says an element revealed late adds render delay and wants LCP within 2.5 s ([optimize LCP](https://web.dev/articles/optimize-lcp)). Whether a fully clipped first frame delays LCP is my inference, so measure it; aim to finish within about 700 ms.
5. **Move scrubbed transforms to `animation-timeline` behind `@supports`, keeping `--p` as fallback.** NRK measured roughly a sixfold drop in per-task cost with this exact pattern (85).
6. **Give the Brain engine a frame-rate governor.** It caps resolution and particle count by viewport but never measures; Vercel adapts from delivered FPS (20) and iyO drops particle count on weak phones (53).
7. **Render a static Brain before JavaScript.** An inline SVG still in the stage means no empty box before hydration and a ready reduced-motion image; "you don't need to do everything real-time" (24).
8. **Add one page-level "Pause motion" control in the nav and react to live preference changes.** Per-scene pause buttons already address WCAG 2.2.2's five-second rule ([W3C](https://www.w3.org/WAI/WCAG22/Understanding/pause-stop-hide.html)); web.dev recommends a single toggle and listening for media-query changes, where `motion.tsx` reads the preference once ([web.dev](https://web.dev/articles/prefers-reduced-motion), [motion](https://web.dev/learn/accessibility/motion)).
9. **Make sure every pinned scene's final state contains all of its copy, and unpin on small screens.** NRK warns that crucial information must not depend on scrolling through an animation (85); Locomotive disables parallax on touch (34).
10. **In Local-first, draw the boundary and attach one measured number per claim.** LM Studio leaves the local and cloud boundary vague (78); Tauri and Bun use a single hard figure with method (79, 80). The ledger's "search queries leave, recordings stay" and the M3 Max timings are the material.
11. **Treat honesty labels as a designed element.** Preview and Experimental badges, and "unsigned, Apple Silicon and Intel" under the download button as Raycast does (70), are the opposite of Opus Clip's inflated proof (63).
12. **Protect the palette from the Lando Norris association.** Lime on near-black is that site's listed palette (44); keep porcelain dominant, limit full graphite-and-lime scenes to Open source and Finale, and lean on the italic serif and a timecode motif in the spirit of The Line's "24 fps" (38).

Guardrails already present in the code and worth keeping: native scrolling, off-screen and hidden-tab suspension of the canvas, a still frame under reduced motion, an `aria-pressed` pause button, no opacity on the LCP headline, and `font-display: swap`.

## 6. Motion storyboard

Scroll lengths are the height of the tall wrapper around a sticky child. "Resolved" means the scene's final state, shown without movement.

| # | Section | Trigger | The single motion idea | Duration or scroll length | Reduced-motion fallback |
| --- | --- | --- | --- | --- | --- |
| 1 | Hero | Load, then loop; pause button | Fragments gather into the Brain, which emits one concept card | Headline in by ~700 ms; 12 s loop | Assembled Brain still with the concept card |
| 2 | Creator problem | Pinned, scrubbed | Scattered tabs and notes snap into one ordered column | 220vh (unpinned on small screens) | Ordered column, resolved |
| 3 | Meet your creative brain | In view; hover or focus on hubs | Signal travels between seven capability hubs | Ambient, with pause; hub focus 420 ms | Static network; hub text as a list |
| 4 | Autonomous research | In view | Reference cards arrive and cluster by theme | 820 ms, 55 ms stagger | Clustered cards, resolved |
| 5 | Original ideas | Scroll-scrubbed (view timeline) | A subject line is rewritten into a premise; lime highlighter sweeps the twist | One viewport of travel | Final premise with highlight |
| 6 | It understands you | Interaction (persona tabs) | The same card morphs between creator types (View Transition) | 420 ms per switch | Instant swap |
| 7 | Interactive demo | Interaction only | The visitor steps the example idea forward; nothing autoplays | 160–420 ms per step | Same steps, no transitions |
| 8 | Idea to script | Pinned, stepped | The concept card unfolds into scenes, then a production page | 250vh, four steps | Full document, resolved |
| 9 | One video → Shorts | Pinned, scrubbed | A 16:9 timeline splits and three segments rotate into 9:16 frames | 220vh | Timeline and three Shorts side by side |
| 10 | Continuous learning | In view, plays once | One loop: approve, reject, and the next idea shifts | 1300 ms, replay button | Static loop diagram with captions |
| 11 | Local-first | In view | A boundary line draws around the machine; only search queries cross it | 820 ms | Drawn diagram |
| 12 | Open source | In view; hover | Licence and repository facts stamp in; contributor tiles tilt to the cursor | 420 ms; ambient with pause | Static |
| 13 | For every kind of creator | In view per card | Each creator composition settles into its frame | 420 ms each | Static gallery |
| 14 | Founder and mission | In view | A single fade for the letter; the signature draws | 820 ms | Static |
| 15 | Launch and community | Interaction | Copy-to-clipboard and form feedback only | 160 ms | Same, without transforms |
| 16 | FAQ | Interaction | Accordion height | 160–420 ms | Instant open |
| 17 | Final CTA | Scroll-scrubbed | The Brain becomes a 16:9 frame with a play mark | One viewport of travel | The finished frame, still |
