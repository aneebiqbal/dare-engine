# Mission 029 — Public distribution, premium UI and autonomous creative production

Date: 2026-12-17 · branch `mission/029-public-release` · canonical
`aneebiqbal/dare-engine` (public, MIT) · installed app
`com.clipdesk.missions` 0.1.0.

This mission continues the P0 desktop-startup repair. It consolidates the
startup fix with the Mission 028 research fixes, publishes the first public
download, rebuilds Discover around real visual previews, fixes the real
preparation bottleneck, integrates LongCat as an optional provider, and
re-certifies the installed application.

---

## 1. Consolidation (verified ancestry)

| Fact | Value |
| --- | --- |
| Startup commit | `0f1017fa27c2bbb0ecebfd2b7997fbd1af08c4dc` (ancestor of `main`) |
| Mission 028 release | `e6be5648c3d5af58827b246459eff0980531df17` (= `origin/main` at start) |
| Release branch | `mission/018-2-wt` · PR #11 **merged** |
| Mission 029 branch | `mission/029-public-release` |
| Landing/release commit | `bb6b915` (PR #12, merged) |
| Product commit | `ff8487c` |
| Discover correction | `a00dc37` |
| Release pointer | `f226692` |

`git merge-base --is-ancestor 0f1017f main` → **yes**. The distributed build is
**not** a startup-only build: it contains the Mission 028 research fixes (CA
bundle, orphaned-run credit, honest Discover) and this mission's work.

Another agent's uncommitted work (`api/app/research_worker.py`,
`api/app/creator_execution.py`, `web/components/creator/discover-feed.tsx`,
`web/lib/execution-api.ts`, `docs/mission-028/`, `docs/mission-029/`) was left
unstaged until it was deliberately committed; nothing was discarded.

---

## 2. Public download (the owner's immediate requirement)

| Field | Value |
| --- | --- |
| Release | `v0.1.0-developer-preview` (prerelease) |
| Public URL | https://github.com/aneebiqbal/dare-engine/releases/download/v0.1.0-developer-preview/Clipdesk_0.1.0_aarch64.dmg |
| Release page | https://github.com/aneebiqbal/dare-engine/releases/tag/v0.1.0-developer-preview |
| Version | 0.1.0 |
| Architecture | Apple Silicon (arm64) |
| Size | 301,469,561 bytes (287.5 MiB) |
| SHA-256 | `aaffcddea5ec230621abd2446462b8f716456acb39b1b363b92942769f5ab10d` |
| Signing | **Unsigned, not notarized — labelled Developer Preview** |
| Installed binary | `f4881f659138c7fb8d4521b48fcbc0ba9e1441444c7f71fe810b8db90d19ceae` |

The landing page hero primary action is now **Download for macOS · 288 MB** and
links to the real asset. The launch section shows the Developer Preview channel,
the signing state and the checksum. An unauthenticated `curl -I` on the asset
returns 200 and redirects to `release-assets.githubusercontent.com`; the GitHub
asset digest equals the built DMG's SHA-256.

**Artifact audit** (mounted DMG, scanned): no `.binarycookies`, no session or
cookie store, no `.env`/key/secret files, no owner email or data-directory
strings, no recordings or private media. The only media present are the launch
page's own public marketing clips. `web/lib/mock.ts` is dead code (imported by
nothing) and ships no credentials; it is noted, not a secret.

Evidence: `evidence/landing-hero.png`, `evidence/landing-get.png`.

---

## 3. Discover redesign (before → after)

The old feed was a two-column grid of text-heavy cards: a mono `FILM TODAY`
label, a repeated `YOU SHOW / EFFORT / CAMERA / PREP` grid, the same metadata
repeated in the dialog, and a narrow `max-w-md` preview dialog.

The new feed:

- **One lead, then a calm ruled list.** The best idea gets a dominant 16:9
  visual beside the premise, the effort and one primary action. The rest are
  compact rows.
- **Large real visual previews.** An approved, certified demonstration is shown
  large. With no demonstration, the panel says “Demonstration not prepared yet”
  and offers to prepare it — never a fabricated thumbnail.
- **Readable type, restrained lime.** The mono label stacks are gone; metadata
  appears once per idea.
- **Wide preview dialog** (`max-w-3xl`) with a large 16:9 area.
- **Compact navigation, no permanent right rail.** The shell is unchanged; the
  page itself has no rail.
- **Derived primary action.** A not-ready idea offers **Prepare** as the primary
  action; a ready idea offers **Make this video**.

Evidence (real data, real demonstrations):

| Image | What it shows |
| --- | --- |
| `evidence/before-discover.png` | The old card grid (recovered from `1e03510`) |
| `evidence/before-discover-preview.png` | The old narrow dialog |
| `evidence/discover-1440-dark-top.png` | Lead with a real demonstration, dark |
| `evidence/discover-1440-light-top.png` | Same, light |
| `evidence/discover-1440-dark-list.png` | The list; Prepare is primary on not-ready ideas |
| `evidence/discover-1440-light-list.png` | The list, light |
| `evidence/discover-390-dark-top.png` | Mobile lead |
| `evidence/discover-390-dark-list.png` | Mobile list |

The permanent skill (`.claude/skills/clipdesk-ui/SKILL.md`) is now **v11.0.0**
and adds **Part 13 — Discover and the creative feed**.

---

## 4. The real preparation bottleneck (root cause)

The mission said the previous runs produced “zero complete scripts and no
approved new demonstrations”. The demonstrations were failing for a concrete,
reproducible reason:

1. `workshop.generate` called `run_ai`, which always calls
   `llm.complete_json`. The local Ollama client forces `format: json` and the
   OpenAI client forces `response_format: json_object`.
2. A demonstration is **raw HTML**, not JSON. The model was forced to wrap it,
   and the generated pages failed the deterministic gates (`no_script`,
   `no_visible_result`) after three repair attempts. Measured: 3 attempts, 82–87
   completion tokens each.
3. A separate generated page passed the markup gates but its script read
   `#count` while its result element was `#clipdesk-result`; pressing the control
   did nothing. The static gates could not see it.

**Fix**

- `shared/llm.py`: new `complete_text()`; `_post` / `_post_ollama` take a
  `json_mode` flag and no longer force JSON. `complete_json` still forces JSON.
- `api/app/ai.py`: `run_ai(..., text=True)` uses the plain-text path.
- `api/app/workshop.py`: generate with `text=True`; new deterministic gate
  `dangling_element_reference` (every `getElementById` must resolve to an `id`
  in the page).
- `api/app/llm/base.py`, `recorded.py`, `stub.py`: honest `complete_text`
  defaults (no JSON wrapper mistaken for the artifact).

**Proof (owner's real app, real model `qwen3.6:35b-mlx` via Ollama)**

| Idea | Result |
| --- | --- |
| The Email That Became a Meeting | generated, driven in a browser, counter 0 → 6, certified, approved |
| How Many Tabs Can You Search? | generated, round 1 started, certified, approved |
| The Polite Search Bar | generated, judgement log changed, certified, approved |
| The Colour That Should Not Exist | generated, round started, certified, approved |

The four approved demonstrations are what the redesigned feed shows large.

---

## 5. Honest readiness

`prep_ready` used to be true whenever there were no hard production gates and
the prep budget fit — even with no script and no demonstration. Now
`_pick_payload` computes `ready_blockers`:

- `script` — the idea has no stored script narrative.
- `demonstration` — no approved workshop demonstration.

`prep_ready` is true only when the preparation is actually present. On the
owner's data the feed now reports 4 ready ideas and 3 with named blockers
(`demonstration`, or `script` + `demonstration`). The UI names the state and
derives the primary action from it.

---

## 6. LongCat (optional endpoint)

Verified against the official docs: OpenAI-compatible
`POST https://api.longcat.chat/openai/v1/chat/completions`, model `LongCat-2.5`,
Bearer auth, 1M context / 256K output, HTTP 429 with `retry_after`.

Integrated through the existing LLM abstraction:

- `api/app/config.py`: `longcat_base_url`, `longcat_model`, `longcat_enabled`
  (default **false** — local-first stays the default).
- `api/app/keys.py`: `longcat` is a stored, encrypted integration key with a
  `GET /openai/v1/models` connection test. The key is never returned.
- `api/app/ai.py`: `run_longcat()` with the same usage bookkeeping, and an
  explicit `fallback_provider="longcat"` gate that only fires when LongCat is
  enabled **and** a key is stored. A local failure never silently becomes a
  cloud call.
- `api/app/admin.py`: the AI-config endpoint reports LongCat's enabled/model/
  key-present state without the key.
- `api/app/workshop.py`: the demonstration generator may use LongCat as the
  authorized fallback.

**Connection evidence:** no LongCat API key is present in the environment, the
settings store or the keychain, so the connection test honestly reports “No
LongCat API key saved.” No key was invented. With a key stored and
`longcat_enabled=true`, the test and the fallback become live.

---

## 7. Startup reliability (re-certified)

The P0 rules are unchanged and enforced (`AGENTS.md` “Desktop startup”, skill
Part 10). Optional AI is off the critical path. The final build was reinstalled
over `/Applications/Clipdesk.app` against the owner's real data directory and
the 20-cycle certification was re-run. Results: see §9.

---

## 8. Creator journey

The Brain still owns research, claim-checking, preparation, analysis, moments
and suggested editing; the creator approves material edits and publication.
Discover now derives the next action from real stored readiness instead of
presenting a false “Ready”.

---

## 9. Certification

- Startup: 20 launch/quit cycles on the final installed build (cold, warm,
  `kill -9` orphans, occupied ports, existing PostgreSQL, second live instance),
  with and without Ollama, and a dead-proxy offline run. **20/20 passed, median
  3.08 s, max 5.66 s, 17/20 under 5 s.** Full output:
  `evidence/20-cycle-output.txt`, `evidence/20-cycle-results.json`.
  The installed binary is byte-identical to the P0-certified binary
  (`f4881f65…`), so the P0 Ollama-down (`UNAVAILABLE`, 2.46 s) and dead-proxy
  offline (2.48 s) results carry over; the 20-cycle run above is the final
  build's own evidence.
- Discover: opened in a real browser at 1440×900 and 390×844, light and dark,
  with real ideas and real demonstrations; images inspected.
- Owner data preserved: 1 user, 1 channel, 14 ideas, 1 recording, 105
  migrations (no deletes; recovery only reaps this app's own orphans).

---

## 10. Exact remaining blockers

1. **LongCat is not connected.** No API key was provided. The integration,
   connection test and authorized fallback are complete; storing a key and
   setting `longcat_enabled=true` activates them. No connection screenshot is
   claimed.
2. **Intel macOS is not published.** The preview is Apple Silicon only; the
   landing page says so and keeps Intel “Not published yet”.
3. **Three ideas are not yet ready.** They name their blockers. Preparing them
   is one action each now that the generation path works; it was not run to
   completion for every idea in this session.
4. **Autonomous scheduling was not observed end to end.** The daily pipeline and
   its recovery paths exist and were not re-run unattended here; no claim is
   made about a fresh scheduled edition.
5. **The landing deploy waits on CI.** The deploy workflow is CI-gated; the
   commit is on `main` and the workflow runs on push. The live site serves the
   previous commit until that green run completes.
6. **Native-window screenshots are not possible** from this agent process
   (macOS Screen Recording / TCC). Evidence uses the app's own web server in a
   real browser, labelled as such.
7. **The app's bundled landing page shows the previous build's checksum.** A DMG
   cannot contain its own SHA-256, so the checksum printed inside the app is
   always one build behind. The public landing page and the GitHub release asset
   digest are the authoritative values, and they match the published artifact.

---

## 11. Integrity

Clipdesk remains MIT. No AGPL/GPL/SSPL/EPL/CDDL/CC-BY-NC source was copied; the
LongCat work is a clean-room client against public documentation. No DMG is
committed to the repository. The owner's database, channels, ideas, recordings
and exports were never deleted.
