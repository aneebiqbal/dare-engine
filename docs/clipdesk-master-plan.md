# Clipdesk — Canonical Product & Execution Plan

**Version:** 1.0 | **Date:** 2026-12-01 | **Status:** proposed canonical product baseline, effective for planning from this conversation.  
**Owner:** Clipdesk product owner | **PM role:** ChatGPT in subsequent project conversations | **Repository:** reconcile actual branch and HEAD before every implementation window.

This document supersedes conflicting *product requirements* in earlier cycle prompts. It does not supersede verified security contracts, design decisions, or historical measurements. Implementation claims must be supported by current repository and runtime evidence. Keep `docs/clipdesk-master-plan.md` in the project repository as the authoritative copy; this delivered file is not yet committed there. Changes to scope require a dated decision entry and owner approval when material. No application code is delivered here.

## 1. Product decision

**Positioning:** the open-source, local-first creator research and production operating system. **Promise:** open Clipdesk, know what is worth creating today, understand why, and have a practical plan to create it. The initial customer is an individual technology, gaming or education creator (including a small content team); the architecture must support other niches without special-casing them. Start with YouTube; other platforms are adapters, not launch requirements.

**Problem:** fragmented tools produce signals or generic suggestions but do not necessarily resolve the creator's daily editorial decision. Clipdesk's owner experienced this directly: a table of unassigned, generic and mixed-niche ideas; ambiguous Refresh; no obvious channel onboarding; raw IDs and unknown readiness; high unexplained scores. These symptoms are observed; whether records came from fixtures, weak generation, stale cache or migrations is unverified. Trace before changing data.

**North star:** percentage of active channel-weeks with at least one evidence-backed recommendation accepted into production and a resulting real deliverable. Track research-to-decision time, user acceptance, completion, correction burden, and repeat usage separately. Do not equate ideas generated, endpoints or tests with value. Monetization within ten original long-form videos is a stretch goal, not a promise or a metric that can be forecast without evidence. A valid no-opportunity result is success when evidence is weak. No mass content farm.

### Competitive position (evidence versus synthesis)

- One of Ten markets outlier discovery and integrated idea/title/thumbnail workflows [1]. Viewstats has outlier search [2]; vidIQ offers outliers, keyword research and AI coaching [3–5]. These are established capabilities, not Clipdesk inventions. Their proprietary datasets and models are not available as open-source assets.
- Creator discussions [6–9] describe combining multiple tools, struggling to find ideas and looking for underserved angles. These are qualitative anecdotes, not validated market size or statistically representative demand.
- **Our synthesis:** differentiate by evidence-to-decision-to-production continuity, channel-specific expertise and feasibility, transparent research, permissioned team handoff, local inference and open-source core. Do not promise superior performance before benchmarking against actual alternatives. Don't try to duplicate a giant proprietary historical database at launch.

## 2. Scope and release order

| Gate | Outcome | Explicit exclusions until gate passes |
|---|---|---|
| G0: Reconcile and secure | Actual install/start, clean current branch audit, route map, scoped auth and provenance inventory | No new feature expansion |
| G1: Daily decision vertical slice | New manual channel → guided persona → live research → qualified opportunity → inspect and approve | No bulk analytics, new model stacks, or broad UI rewrite |
| G2: Production handoff | Approved opportunity → assign Creator → dossier/script → actual PDF → version review | No automatic publishing |
| G3: Media delivery | Actual source recording → distinct editable 30–40s Shorts where appropriate → captions/audio → render and review | No full NLE replacement |
| G4: Repeatable intelligence | Scheduled channel research, authorized metrics, adaptive strategy and reliable daily operations | No unapproved derived YouTube analytics |
| G5: Public beta | Installable local runtime, licensing, threat model, reproducible tests, onboarding and real creator feedback | No claims of Windows/signing/Urdu/analytics unless certified |

G1 is the release wedge: a useful research tool even without editing, OAuth or paid data. G2–G5 extend the same product. Do not create a new parallel app, repository, database or `v2` route family simply to implement this plan. A public research-only beta may ship after G1 plus applicable G5 security, policy, licensing and installation checks; label later modules accordingly. Existing working features are retained and linked, not promised as newly certified.

## 3. Experience architecture

### Primary workflow

1. Admin opens Today. If no channels exist, onboarding is the primary CTA.
2. Add a channel: planned (no external account required), existing public reference, or authorized connection. Interview collects name, niche, languages, region, audience level, creator expertise, original point of view, equipment, format, time, content pillars, exclusions and goals. Unknown is valid; distinguish user-provided, observed, inferred and confirmed fields. Draft/resume and editable strategy preview.
3. Save channel, versioned persona and strategy transactionally. Create a durable initial research job if authorized; channel remains usable if research fails.
4. Today shows one best opportunity, up to three alternatives, next action, why now, evidence coverage, effort, last run and warnings. No metric wall. Start research and reload results are separate actions.
5. Research Lab supports autonomous discovery or a specific question. Inspect stages, real counters, sources, gaps and candidate rejection. Continue a run without overwriting its history.
6. Opportunity detail shows a one-minute brief, viewer promise, original angle, why now, references, observed demand, contradictions, format, production feasibility, assessment and readiness. Approve an idea for production separately from approving a script for publication.
7. Approved project is available for assignment; Creator/Gamer sees it on Today immediately after login. Team can research further, add findings, edit drafts, submit revisions, download version-bound PDFs, record and upload. Admin sees changes and approves correct versions.
8. Import owned media, choose clips, review editable decisions, render actual files, review before authorized publication. Learning uses actual outcomes or manually entered observations, clearly identified.

### Navigation and right-hand panel

**Admin:** Workspace (Today, Channels, Research Lab, Opportunities, AI Advisor); Production (Production Board, Calendar, Creator Team, Media Library, Clip Studio); Growth (Publishing, Analytics, Monetization); System (AI & Sources, Jobs, Settings). Group progressive disclosure; expose relevant routes only, and use real setup states for missing credentials. **Creator:** Today, My Assignments, Research Lab, AI Advisor; Scripts & Briefs, Record, My Recordings, Clip Studio, Shorts, Long-form; Review & Submit, Calendar, Profile/Settings. Existing Gamer authorization remains compatible; user-facing label Creator. Games and Pool remain contextual libraries, not dominant planning destinations.

Global header: active channel selector, add channel, search, active jobs, notifications, account. Default context scoped to channel; explicit authorized All Channels view only. Ignore stale in-flight responses during switching. Right-hand inspector is contextual: channel persona and next action on Today; evidence/contradictions during research; assignment and version status in Production; caption/crop/audio controls in Studio. Don't force identical cards or side panels on every screen. Follow latest approved `docs/design-direction.md`; retain approved typography and agency-grade identity; do not randomly change colors. Raw enums and IDs are never the primary user-facing labels.

## 4. Domain and service boundaries

Keep existing Postgres, durable jobs, local Ollama/MLX, backend API and frontend unless evidence justifies a change. One canonical entity model, one research pipeline, one scoring contract. Audit real schemas before naming migrations.

- Identity: workspace, user, membership, channel, channel membership, creator persona/version, strategy/version, connection. Workspace/channel scope applies to all resources and jobs, including exported files and advisor sessions. Creator can access permitted projects, not every private channel. Role and project permissions checked at API and data layer. Public references do not imply account ownership.
- Evidence: run context snapshot, plan, query/request, source policy, source item, passage, observation, claim, relationships and provenance. Distinguish externally retained data subject to policy from creator-owned original work. Do not promise permanent third-party snapshots; purge/refresh according to source rules.
- Editorial: candidate, qualification decision, opportunity version, assessment version, research dossier, script/version/claim, approval and feedback. Preserve previous assessments and labels. No new published opportunity without channel and run provenance.
- Production: project, assignment, task, comment, review, notification, recording, transcript, clip, edit decision version, asset/license, render/export, publishing draft, authorized performance observation.
- Execution: existing queue, job leases, checkpoints, events, attempts, provider quota, model metadata, resource budgets. Durable server state is authoritative; UI uses streaming or polling with reconnect; client storage is only preference/cache.

Interfaces to reconcile: create/update channel and versioned persona; start/reload/cancel/resume research; stream/poll run events; list channel opportunities; continue investigation; approve and assign transactionally; script revision/claim repair; export PDF; ingest/render/review; authorized analytics refresh. Validate permissions at every boundary. Idempotency keys and optimistic concurrency prevent duplicate approvals, jobs and conflicting edits. Outbox or equivalent transactional event delivery prevents assignment notification loss.

## 5. Research architecture — the core IP

### 5.1 Separate signals, claims and editorial decisions

A signal is an observation (release, public video metadata, community question, licensed trend index). A claim is an assertion linked to one or more exact passages. An opportunity is a creator-specific hypothesis about a valuable video. A script is an expression of that hypothesis and validated facts. Do not treat signals as predictions or a reference link as entailment. Keep vendor claims attributed and conflicting evidence visible.

### 5.2 Bounded adaptive pipeline

1. **Context:** snapshot channel, persona/strategy version, prior ideas/rejections, date, locale, production constraints and permitted source capabilities. Avoid sensitive data in search queries.
2. **Plan:** local LLM generates a typed query plan covering event discovery, audience needs, existing coverage, competing explanations and feasibility. Mix topic discovery and question-first search; no mandatory user keywords.
3. **Scout:** deterministic async adapters retrieve across allowed source families. Per-source deadlines, rate limits, byte caps, robots/terms and quota budget. Keep valid partial results. A search snippet is a lead, not verified evidence.
4. **Extract:** fetch permitted pages with DNS-pinned SSRF protections and redirect validation; extract clean passages, canonical URL, dates, source quality, observation time, fingerprint and rights/retention. Remove untrusted instructions; no executable retrieved content. Do not store full copyrighted material unnecessarily.
5. **Retrieve:** normalize, exact and semantic dedupe; FTS plus optional local embeddings, RRF and cross-encoder reranking on a bounded candidate pool. Use local storage already present; evaluate pgvector availability in packaged runtime before making mandatory.
6. **Cluster:** group by audience question/event/problem, distinguish independently corroborating sources from syndicated copies. Track novelty versus prior runs and previously rejected angles.
7. **Gap loop:** identify missing evidence, demand, competing videos, contradictions, practical feasibility. Replan narrowly; stop on sufficient coverage, marginal information gain, time/budget limit or source exhaustion. No unbounded agent loops; no LLM acting as web browser without tools.
8. **Qualify:** hard gates before generation; create a small candidate portfolio with original contribution and proposed experiment if appropriate. Score independently of script length and source quantity.
9. **Synthesize:** one recommended opportunity and up to three alternatives; each states audience, viewer promise, why now or evergreen, exact evidence, known unknowns, format, required preparation and effort. Save rejected reasons.
10. **Deepen/produce:** only after selection or explicit configuration, retrieve additional sources, write structured research dossier, plan claims, generate dialogue and scenes, validate and repair targeted failures. Don't spend full-script inference on weak candidates.
11. **Persist:** checkpoints and immutable provenance of creator-owned outputs; source policy refresh/deletion applies independently. Record real timings, counts, model digest/context, prompt version, mode and failures. Revalidate claims after relevant source expiry or script changes.

### 5.3 Research modes and proposed initial budgets

| Mode | Query budget | Fetch budget | LLM calls target | Output |
|---|---:|---:|---:|---|
| Quick | 4–8 | 12 | 2–3 | Leads, candidate summaries, no full scripts |
| Daily | 8–16 | 30 | 4–6 | One strong recommendation + up to 3 alternatives |
| Deep | 15–30 | 60 | 6–12 | Selected opportunity dossier, 15–40 relevant sources if available, script on request |

These are proposed ceilings/default envelopes, not quality guarantees or measured times. Apply stricter provider quotas, per-user budget, concurrency and host limits. Count every pagination request. Report actual number of unique usable sources and failed attempts. Reuse compliant fresh evidence, label cached versus live, and preserve run parent links. Benchmark and adjust without hiding failures.

### 5.4 Sources and access policy

Default no-key sources: permitted official project feeds, HN Algolia, curated RSS/Atom, public documentation and allowed project APIs. Gaming official announcements/patch notes; technology GitHub releases, arXiv, Hugging Face and official engineering blogs. Use existing GDELT only when healthy; prior reports show intermittent failure. Expand via source registry, not hardcoded universal scraper. Add search provider adapters (user-configured metasearch or approved API). SearXNG is an optional separately deployed AGPL service; it is not guaranteed free reliable upstream data [14].

YouTube is optional but important: official Data API for permitted current video observations, Analytics API for authorized own-channel metrics. Current quota docs describe separate search and upload buckets; do not hardcode old quota assumptions [16]. YouTube developer policies restrict derived data and longer storage; approved analytics cases have additional permissions, otherwise disable outlier ratios, historical views and any derived features that require approval. Verify exact use case before shipping and enforce refresh/deletion rules, including cached derived outputs and exports where required [17–19]. Show raw permitted observations with dates and source labels; do not assume public information is unrestricted. Independent editorial judgment must not disguise restricted derived API metrics.

Google Trends official API is alpha [20]; conditional access, not promised. Relative indexes are not search volumes. Reddit commercial use or other nonpermitted API use requires a separate agreement [21]; X API access is conditional and credit-priced [22]. Treat these as optional adapters with credentials/approval and budget; no proxy rotation, account farming, unauthorized scraping or quota circumvention. Public articles can be discovered through permitted search; their rights still apply. No paid dependency by default. Local model runs offline; fresh internet research cannot work offline.

### 5.5 Open-source implementation candidates

| Candidate | Verified evidence level | Reuse decision |
|---|---|---|
| Local Deep Research [10] | MIT license, docs describe strategies, engine adapters and egress modes; full source not audited | Reference engine routing, bounded research and privacy; adapt a small component only if it improves existing pipeline |
| GPT Researcher [11] | Apache-2.0 root license; inspected `multi_agents/agents/researcher.py` separates research and reporting, carries parent/subtopic context | Reference planning and subtopic continuity, don't inherit external provider defaults or entire orchestration |
| STORM [12] | MIT license and documented knowledge-curation architecture; module directory fetch failed | Reference coverage planning and structured report outline; no blind imports |
| Trafilatura [13] | Apache-2.0 repository license/metadata | Benchmark as permitted-page text/metadata extractor against current implementation |
| SearXNG [14] | AGPL-3.0 repository and engine interface docs | Optional HTTP connector, respect AGPL obligations for any distribution/modification and upstream terms |
| pgvector [15] | Hybrid retrieval docs with RRF/cross-encoder examples | Optional in existing Postgres; benchmark against FTS and existing embedding implementation |
| Sentence Transformers [23] | Repository docs describe local retrieval and rerankers | Benchmark one small multilingual embedding and one reranker, verify code/weight licenses separately |
| OpenOutlier / YT Niche Finder / Outlier Lab [24–26] | Prior screening; source-level audit incomplete | Learn workflow, collector and reference-library patterns. Do not copy metrics or browser-interception logic; check licenses, permissions, tests and API policy before adopting |

Every adopted component gets a pinned commit/version, SPDX license, notices, transitive SBOM, source file/function, rationale, test coverage, resource footprint, and fallback. Review model weights/data separately. Public repositories with absent/unclear license are design references only. No wholesale forks. Avoid external frameworks if existing queue and small typed Python stages suffice. The current system uses a 14B-class configured local model; a 16k context tag does not establish a different parameter count. Inspect actual digest, license and resource use. Benchmark current model before adding alternatives. Keep deterministic parsing/rules separate from LLM calls and avoid expensive agent-to-agent chatter.

## 6. Editorial contract and evaluation

Use existing editorial rubric if compatible; version changes rather than creating duplicate scoring systems. Hard gates: channel fit, specific viewer promise, original angle, feasible production, evidence for factual premises, nonmisleading title, provenance, no duplicate, rights/compliance. Candidate with missing critical evidence stays in research queue. Editorial hypotheses can qualify as experiments if clearly labeled. Avoid cross-niche lexical matches (e.g. recipes for developers). No generic "future of AI" titles without a unique researched subject.

Proposed 0–4 anchored dimensions/weights: channel/audience relevance 20, evidence quality 20, demonstrated audience need 15, originality 15, hook/payoff 10, expertise/feasibility 10, timing 5, strategic value 5. Score only allowed, evidenced inputs; 0 absent, 1 weak, 2 plausible, 3 strong, 4 exceptional with concrete justification. Keep existing rubric if proven, migrate only after comparison. Missing data does not become zero demand or a high confidence score. Show coverage and readiness separately; do not turn assessment into viral probability. Proposed launch qualification: no hard gate failures, evidence-backed factual premise, at least relevance and originality >=3, score threshold calibrated on human labels (not predeclared as validated). If no candidates qualify, surface gaps and retry options. Show explanation instead of bare 96.3.

Claim-level validation: exact passage support, numeric/entity/date/negation checks, semantic entailment where measured, attribution, contradiction. Preserve statuses and version/fingerprint binding. Repair targeted sentences with bounded attempts, remove or mark verification-required if unresolved. Never upgrade labels merely to pass. Retain creator assertions distinct from external facts. Approval for further research != publication approval. Versioned PDF and script approvals stale after material edits; no silent overwrites.

## 7. Production and media contracts

Dossier: objective, viewer problem, source-backed background, references, keywords (measured or suggested explicitly), relevant videos, comparisons, uncertainties, original experiment, practical preparation. Script: full spoken dialogue, exact hook and alternatives, viewer promise, scene timings estimated from configured speech rate, visuals, B-roll, demo steps, payoff, closing, claim refs. Livestream: rundown, segments, live demonstrations, audience prompts, tech checklist and clipping plan, not rigid monologue. Shorts: coherent hook/context/payoff.

PDF: actual locally rendered research pack, clean script, checklist, teleprompter and full production pack; hyperlinks, page numbers, version IDs, readable typesetting, Unicode/RTL and glyph coverage. Validate rendered pages. Export metadata includes scope, artifact checksum, source/version references, staleness and access control. Do not retain source material in violation of source policies.

Production states: approved idea → assigned → researching/preparing → script review → ready to record → recorded → editing → review/changes requested → ready to publish → published → learning/archive. Valid transitions, assignment history, deadlines, revisions, notifications, project comments. Source originals immutable; export success requires actual artifact; publication requires actual confirmation, not export status.

Media: reuse existing clip pipeline, local ASR and FFmpeg. Accept owned local recordings, authorized folder/SSD and permitted URLs. Detect duplicates, corrupted media, missing audio, disconnects, disk pressure. Transcript meaning + visual/audio/speech signals produce distinct candidates, prefer 30–40s if complete. Editable versioned edit decision list, crop keyframes, cuts, captions, audio, assets, rendering. Preserve code/HUD/demos, no jitter, no misleading splice. Clean captions and speech, source-appropriate quality, optional licensed music/TTS, verified rights and attribution per asset/voice. If none approved, export without music. Urdu/English/mixed captions and PDF shaping must be measured independently of ASR WER/CER. Output QA decodability, resolution, sync, duration, audio levels, caption placement, frozen/black frames and provenance; human review for editorial quality. No automatic publishing, no unauthorized voice cloning. Local hardware constraints and platform support explicit.

## 8. Operational and security architecture

Startup: migrate safely, start owned local services, check health, discover local model, restore job leases, queue due schedules once, load dashboard. No duplicate schedule jobs; timezone-aware catchup and missed-run explanations. Local powered-off machine does not research. Team mode requires an explicit secured shared runtime and shared authorized storage; no unauthenticated LAN bridge or arbitrary local path access. Separate local single-user operation from remote team deployment; document provisioning and authentication. Use existing desktop runtime work rather than rebuilding it; verify actual current installer, signing, IPC boundary and native shutdown.

Security gates: workspace/channel/project isolation via HTTP and DB, scoped file downloads, OAuth consent/revocation, source data TTL/purge, SSRF DNS/redirect checks, prompt injection containment, secrets redaction, loopback auth, native IPC allowlists, symlinks, archive/delete active job behavior, job lease races, model integrity and disk limits. No production writes during tests. Separate worktrees, databases, ports and GPU schedules for parallel work. No push/deploy without authorization. Reconcile unresolved GitHub token exposure and license of watermarked media fixture from historical report; owner must revoke exposed credential. No public release with open critical/high security issue or distribution rights gap.

## 9. PM execution plan and acceptance

| Milestone | Proposed effort | Dependency | Exit evidence |
|---|---:|---|---|
| M0 audit and containment | 6–10h | current repo/runtime | screenshot reproduction, actual root cause, route/provenance matrix, isolation plan |
| M1 channel-first vertical slice | 12–20h | M0 | normal login → add channel → live research → one qualified opportunity, browser recording/run IDs |
| M2 research upgrade | 20–35h | M1 | benchmark baseline vs upgraded pipeline, real sources, quality review, policy gates |
| M3 team + production | 12–20h | M1, editorial contract | admin approval → Creator assignment → deeper research → script/PDF → review, persistence and isolation |
| M4 media | 20–35h | M3 | distinct real edited Shorts and output inspection, source rights, caption/audio tests |
| M5 repeatability + growth | 12–20h | M2–4 | restart and catchup, authorized metrics or honest setup, next-video learning |
| M6 distribution/public beta | 12–24h | appropriate product gates | signed/unsigned status honest, install smoke tests, security/licensing and real creator usability |

Effort estimates are planning assumptions after prior work, not delivery promises. Re-estimate after audit; no forced elapsed time. Parallel only disjoint work; integration is sequential and tested. Keep one prioritized backlog: P0 primary journey/security/provenance; P1 research quality and handoff; P2 advanced media and learning. No scope expansion while core daily workflow is broken. Start with a technology channel and a gaming or education channel to certify meaningful personalization.

### Initial backlog tickets

- CD-001 reproduce Refresh; distinguish reload and new durable run, error/loading/progress, duplicate click test.
- CD-002 reconcile sidebar and routes; make Channels and Today canonical, redirect old routes, Creator landing.
- CD-003 create manual channel interview and persona version; initial research from UI; restart and draft recovery.
- CD-004 inventory legacy/test-looking records, audit provenance, safe quarantine; retain history, never delete unknown data automatically.
- CD-005 enforce scope in all primary paths; cross-user and cross-channel HTTP tests; stale response protection.
- CD-006 real source registry/capability policy and query budgets; separate current raw observations from restricted derived metrics.
- CD-007 gap-driven adaptive pipeline and hybrid retrieval experiment; compare to current baseline.
- CD-008 evidence-first editorial qualification, generic candidate rejection and score explanation.
- CD-009 opportunity detail + research continuation; run IDs, evidence and readiness.
- CD-010 transactional approval/assignment and Creator home; versioned revisions and review.
- CD-011 dossier, recordable script, targeted repair, real PDF; validate visual output.
- CD-012 actual long-video-to-Shorts; caption/audio/rights/output QA; editable timeline.
- CD-013 scheduled research/restart/resource controls; optional authorized analytics and publishing handoff.
- CD-014 release assessment, install, licenses, accessibility, onboarding and user evaluation.

### Benchmarks and release gates

Before changing research, freeze comparable run inputs and mode, model digest, hardware, provider availability, date and context. Evaluate at least 3 personas, 6 niches eventually, 30 real opportunities and 100+ claim/evidence pairs (synthetic and human-labeled separate). Initial vertical slice requires two real channel runs with different personas, no unrelated opportunities, no fixture leakage, source links correct in audited sample, zero silently approved unsupported claims, and actual user journey. Proposed targets after baseline: >=80% human-rated relevant/specific top recommendations, >=70% preferred over current baseline in blinded comparisons, zero known fabricated references, reduce time-to-decision without lowering evidence coverage. No guaranteed perfect output. Record eligible denominator and no-result rates to prevent gaming. Use human labels with disagreements; don't label AI-generated assessments as humans. Record time to first evidence/opportunity, p50/p95 total time and memory, source costs, retention policy checks, click-to-completion and recovery.

Normal login acceptance: create manual channel, research without database seeding, see real counters, inspect references, deepen, approve, assign, creator login, revise/submit, download actual PDF, restart; then media export journey. Test invalid/no model, no network, quota, no evidence, no qualifying ideas, cancellation/recovery, rapid switching, invalid approval, duplicate actions, revoked membership, missing artifact and interrupted render. Run isolated unit/integration/acceptance, clean build and browser console at 1280×800/1440×900/1920×1080; screenshot real data. Do not inherit historical test counts as current evidence.

## 10. Open-source launch and learning loop

Keep local research, persona, core production and export available without mandatory subscription or cloud inference. Recommend a permissive license for original code only after checking owner commitments and all dependency obligations. Publish installation instructions, sample data labeled fixtures, connector API policies, reproducible evaluation harness, contribution guidelines, security contact, SBOM, privacy and limitations. Optional provider costs clearly exposed and user-controlled; later hosted/team service may fund development, not required for local core. Avoid centralizing private channel data. Opt-in telemetry only, no collection of private scripts/media by default.

Validate with 5–10 consenting creators across a few niches, then measure week-one repeat usage, accepted recommendations and real production completion; this is a proposed pilot, not completed research. Interview creators about time spent selecting ideas and corrections, compare against manual process and available competitor workflow. Improve recommendation quality before broadening platforms. Publish honest benchmark cases and failures, not marketing claims of guaranteed views.

## 11. Working truth and reporting

Maintain this document, a single backlog, a decision log and a current status report. Record each sprint against ticket IDs with actual HEAD, scope, verified commits, real screenshots/run IDs/artifact paths, tests actually run, quality metrics, defects and blockers. Classify independently: implemented, unit-tested, integration-tested, live-verified, human-reviewed, release-certified, blocked, not implemented. PM should respond to incoming agent reports with a decision (accept, conditional accept, reject), next highest-priority ticket and exact acceptance gate; not another broad mandate. Historical reports are evidence only for their exact date/tree. The last user-observed UI still failed the channel-first workflow. Current source tree and service runtime have not been independently inspected in this research window. Never declare completion based on an older report.

## 12. Sources and limitations

Research screen conducted 2026-12-01. Links below are the primary selected register; some references from the immediately preceding research are carried forward as candidates. Public pages, search excerpts and selected source files were inspected, not complete cloned repositories or executed third-party projects. Source-directory fetches for STORM and Local Deep Research failed. No full code audit, adoption benchmark, hands-on competitor trial or user survey was conducted. No X posts independently read; X access documentation was screened. Recommendations, budgets, scores, milestone estimates and targets are synthesis, not measured product results. Verify exact licenses and policies at implementation time.

[1] https://1of10.com/features ; https://1of10.com/about
[2] https://viewstats.zendesk.com/hc/en-us/articles/22966946776091-Outliers-Tool
[3] https://support.vidiq.com/en/articles/9660010-outliers
[4] https://support.vidiq.com/en/articles/9421214-keywords-research
[5] https://vidiq.com/features/ai-youtube-coach/
[6] https://www.reddit.com/r/NewTubers/comments/1nl0dqr/a_list_of_all_the_tools_that_i_use_to_keep_track/
[7] https://www.reddit.com/r/NewTubers/comments/1xenikr/which_tools_do_you_recommend_for_someone_revivng/
[8] https://www.reddit.com/r/PartneredYoutube/comments/1stnjsk/how_do_you_guys_research_your_video_ideas/
[9] https://www.reddit.com/r/NewTubers/comments/1v2us0a/how_to_research_a_channel_niche_or_just_dive_in/
[10] https://github.com/LearningCircuit/local-deep-research ; https://github.com/LearningCircuit/local-deep-research/blob/main/LICENSE ; https://github.com/LearningCircuit/local-deep-research/blob/main/docs/search-engines.md ; https://github.com/LearningCircuit/local-deep-research/blob/main/docs/egress-modes.md
[11] https://github.com/assafelovic/gpt-researcher ; https://github.com/assafelovic/gpt-researcher/blob/main/LICENSE ; https://github.com/assafelovic/gpt-researcher/blob/main/multi_agents/agents/researcher.py
[12] https://github.com/stanford-oval/storm ; https://github.com/stanford-oval/storm/blob/main/LICENSE
[13] https://github.com/adbar/trafilatura ; https://github.com/adbar/trafilatura/blob/master/LICENSE
[14] https://github.com/searxng/searxng ; https://github.com/searxng/searxng/blob/master/docs/dev/engines/engine_overview.rst
[15] https://github.com/pgvector/pgvector ; https://github.com/pgvector/pgvector-python/blob/master/examples/hybrid_search/rrf.py
[16] https://developers.google.com/youtube/data/determine_quota_cost ; https://developers.google.com/youtube/data/reference/rest/v3/search/list
[17] https://developers.google.com/youtube/terms/developer-policies
[18] https://developers.google.com/youtube/terms/derived-metrics-policy
[19] https://developers.google.com/youtube/terms/developer-policies-guide
[20] https://developers.google.com/search/apis/trends
[21] https://redditinc.com/policies/data-api-terms
[22] https://developer.x.com/
[23] https://github.com/huggingface/sentence-transformers
[24] https://github.com/theograe/open-outlier
[25] https://github.com/MikiDevStudio/YT-niche-finder
[26] https://github.com/spiritpaper/outlier-lab
