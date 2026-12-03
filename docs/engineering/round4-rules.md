# ClipDesk round 4 — shared rules and contracts (read fully before starting)

Repo: /Users/mac/Desktop/products/clipdesk. You work in YOUR OWN git worktree (the Agent tool
created it; `git rev-parse --show-toplevel` tells you where). Never edit files in the main
checkout at /Users/mac/Desktop/products/clipdesk — another tool (opencode) and the integrator
commit there concurrently. Commit verified work on your worktree branch with clear messages
(code only: never commit .png/.jpg/.pdf or anything under docs/screens). The integrator (agent A)
merges your branch. Do not push, merge into main, open PRs or deploy.

## Product goal of this round
The owner opens ClipDesk, picks an interest (e.g. "Video editing"), and receives 4–5 genuinely
entertaining, original, easy-to-record video concepts grounded in real audience problems; picks
one; gets a complete natural spoken script in short beats with scene-by-scene directions; follows
a recording workspace; exports a production PDF; and the system learns from their feedback.
The current ideas are too technical, boring, predictable and hard to produce. Fix the
intelligence itself, not the presentation. PRIORITY: the topic → 4–5 concepts → recordable
script vertical slice comes first. Build code, not planning documents.

Breakthrough Pulse (the owner's channel) proposed creative identity, editable, an AI proposal not
a confirmed fact: "Making technology unexpectedly entertaining." Subjects: AI, video editing,
software engineering, tech experiments, productivity, gaming tech, creative tools, digital
inventions, emerging tech. Personality: curious, humorous, playful, inventive, surprising,
intelligent but accessible, visual, human. Technology is the subject; entertainment, discovery
and useful transformations are why people watch. Never hard-code this as the only channel —
every channel gets its own persona.

## Hard rules (org security policy + owner rules; violations are blocking)
- Never read, print, log or commit secret values (.env*, keys, tokens, passwords, kubeconfigs).
  Use secrets by reference only (env vars passed to processes). If you find a secret in a file,
  stop and report it; do not copy it.
- Managed database (Neon, used by clipdesk-api-1 and production): READ-ONLY for you, and only
  through `docker exec clipdesk-api-1 python -c ...` using app.db.read. No writes, no migrations,
  no deletes. Owner data must be preserved.
- Do not touch: production VPS, clipdesk-api-1/clipdesk-worker-1/clipdesk-web-1 containers,
  the LaunchAgent com.clipdesk.worker, the opencode worktrees, or the iso "certc" stack
  (ports 18060/28060). Do not restart Docker or Ollama. Do not change global settings.
- Paid providers (Tavily, Exa, Firecrawl, SocialCrawl, YouTube quota): recorded fixtures first.
  Real calls only to verify, only through the app's existing budget guards, never raise caps,
  max ~15 real paid-provider calls per agent; report the count. No purchases. Hacker News stays
  disabled. No scraping of restricted captions or ToS-restricted sites; respect robots/terms
  and copyright. No external publishing.
- Local model: the Mac (M3 Max, 36 GB) is shared. qwen2.5-coder:14b is resident (~15 GB) and
  serves the live worker. For real-model runs use qwen2.5-coder:14b ONLY (so no second heavy
  model loads). Only agent G may load other models, for benchmarks. Never use `*:cloud` models.
- No fabrication: no fake research, invented facts, experiment results, reactions, interviews,
  view forecasts, competitor CTR/retention/revenue, or human feedback. If evidence is
  insufficient, say so and label output "exploratory". Never show a silent empty success.
- Do not report a feature as working unless you exercised the real implementation and the user
  journey it belongs to. Say plainly what was simulated (fake worker, fixtures).
- Don't do destructive or irreversible actions outside your own isolated database.

## Your environment
- Isolated API: `scripts/isolated_stack.sh up <name> <port>` from your worktree (mounts your
  worktree's api/app; own database clipdesk_iso_<name> in clipdesk-test-db-1; dev sign-in on).
  `reset` recreates the DB. Your name and port are in your brief. WEB_ORIGIN is port+1000.
- Real model on your isolated stack: run `local/worker_client.py --api http://127.0.0.1:<port>
  --model qwen2.5-coder:14b` with a device token you pair on YOUR isolated stack (read
  local/worker_client.py and api/app/worker_protocol.py for pairing). Or the simulated device
  `scripts/qa_journeys.py fake-worker` (label results SIMULATED).
- Web: in your worktree run `cd web && npm ci` (own node_modules; never symlink to another
  checkout), then `npx tsc --noEmit` and `npx next build` (or `next dev -p <port+1000>` with
  NEXT_PUBLIC_API_URL pointing at your API — check web/lib for the env var name).
- Tests: `.venv` lives in the main checkout; use
  `/Users/mac/Desktop/products/clipdesk/.venv/bin/python -m pytest tests/unit -q -p no:cacheprovider --deselect tests/unit/test_scheduler.py::test_an_optional_call_never_parks_early`
  from your worktree root (agent G owns fixing that hanging test). macOS has no `timeout`.
  Run the suite before each commit; keep it green; add tests for what you build.
- Browser: use Playwright from the main venv or web/node_modules (scripts/qa_journeys.py has
  helpers). Save screenshots under docs/screens/r4/<your-letter>-*.png (never committed).

## File ownership (edit others' files only minimally, commented `# round4/<letter>:`, and list
## every such edit in your report)
- A (integrator, not an agent): merges, main.py router registration conflicts, final wiring.
- B persona/competitors: channel_profile.py, channel_context.py, playbook.py, new
  competitor_intel.py, docs/creative-playbook.md; web: channel-profile-*, channel-strategy-*,
  new web/components/persona/*. Migration 0088.
- C research/audience: web_research.py, research.py, research_worker.py, topic_discovery.py,
  trending.py, topics.py, provider.py, socialcrawl.py, new audience_problems.py,
  new api/app/sources/*; retrieval/evidence functions in intelligence.py. web: topic-suggestions,
  new web/components/topic-intel/*. Migration 0090.
- D creative invention: creative.py, qualification.py, pairwise.py, opportunities.py,
  new creative_lab.py; ideation/qualification/selection functions in intelligence.py;
  skills/candidate-qualification, curiosity-check. web: new web/components/creative-lab/*.
  Migration 0092.
- E scripts/packaging/fact-check: scripts.py, script_studio.py, claims.py, hooks.py,
  longform.py; script stage in intelligence.py; skills/claim-validation. web: script-studio
  components, claim-review.tsx, new web/components/script/*. Migration 0094.
- F skills + learning: new api/app/skills/ package (registry/runtime), skills/* directory
  structure and manifests, pipeline_catalog.py, personalization.py, new creative_memory.py,
  idea feedback handling in ideas.py (idea_feedback only). web: new web/components/skills/*,
  web/components/learning/*. Migration 0096.
- G performance/orchestration: scheduler.py, remote_inference.py, ai.py, llm/*, telemetry.py,
  execution_center.py, execution.py, pipeline.py, worker_protocol.py, local/worker_client.py,
  config.py stage budgets; benchmarks/. web: hardware-monitor, execution-center. Migration 0098.
- H UI/UX: everything in web/ not listed above (layout, nav, dashboard, channel workspace,
  globals.css, right rail, ideas tab, styling); it mounts other agents' components.
  dashboard.py, ui_feeds.py, overview.py. Migration 0102 if needed.
- I production/editing/PDF: pdf.py, dossier.py, production.py, clips.py, studio.py, director.py,
  worker/ (render/transcribe), new recording workspace backend (recording.py); web:
  production-*, new web/components/recording/*, web/app/production/*. Migration 0100.
- Shared contracts: if you need another agent's data, read it from the DB/API they expose; put
  the contract (endpoint, JSON shape) in docs/contracts/round4-<letter>.md in your worktree.
- Migrations: use your allocated number (and +1 if you need two). Additive only (new tables /
  nullable columns / indexes). Never drop or rewrite existing data. Production runs older code
  against the same managed DB, so new columns must be nullable and old code must keep working.

## Report (your final message, ≤ 700 words)
What you built (files), what you verified and how (real vs simulated), real example output
(e.g. actual concepts/script excerpts produced), measurements, test results, edits to files you
don't own, open issues. Your branch name and the final commit hash.

## Cross-agent contracts (code against these now; the owner implements them; callers must
## degrade gracefully — try/except ImportError/AttributeError/KeyError → existing behaviour)

1. Persona brief (owner B): `app.channel_profile.creative_brief(channel_id: str) -> dict`, ≤ 2 KB
   when JSON-encoded: {identity, positioning, audience_segments[], personality[], humor_style,
   storytelling[], formats[] (signature formats: {name, mechanism, example_shape}),
   production_capabilities[], interests[], dislikes[], boundaries[], preferred_duration,
   language, narration_style, growth_objectives[], provenance: {field: "confirmed"|"inferred"|
   "approved"|"edited"}, version}. Only approved/confirmed fields are binding; inferred fields
   are hints.
2. Creative memory (owner F): `app.creative_memory.retrieve(channel_id, purpose, topic=None,
   limit=8) -> list[{kind, text, weight, source}]` (kind ∈ liked_pattern, rejected_pattern,
   preference, audience_question, production_note, open_opportunity) and
   `app.creative_memory.record_signal(user_id, channel_id, idea_id, signal, note=None)` with
   signal ∈ more_like_this, less_technical, funnier, more_surprising, easier_to_record,
   too_generic, too_difficult, different_direction, not_my_audience, liked, rejected, archived,
   selected_title, selected_thumbnail, script_edited, recorded, published.
3. Audience problem map (owner C): the topic run cache gets `cache["audience_problems"]` =
   list[{id, problem, who, evidence_ids[], quote (≤ 200 chars, attributed), signals:
   {mentions, recency_days, sources}, kind: frustration|confusion|slow_task|expensive_tool|
   outdated_tutorial|misunderstood_feature|repetitive_task|unusual_problem, opportunity}]
   and `app.audience_problems.for_run(run_id) -> list` (persisted). Empty list = "no evidence";
   never invented.
4. Idea artifact (owner D): ideas keep the existing `concept` dict and add (all in the idea's
   JSON, additive): premise_sentence, target_audience, reason_to_watch, audience_problem_id,
   supporting_evidence_ids[], original_contribution, mechanism (creative mechanism name),
   humor_mechanism, twist, visual_direction, viewer_payoff, production_effort {level:
   easy|moderate|hard, why}, required_resources[], packaging: [3 × {title, thumbnail:
   {composition, focal_point, contrast, text (optional, ≤ 4 words), curiosity}}],
   readiness: concept_ready|script_ready, exploratory: bool, critic_notes[].
5. Script scenes (owner E): scripts keep `narrative` beats (beat, narration, visual,
   duration_seconds) for compatibility and add `scenes`: [{n, purpose, duration_s, say:
   [short spoken lines], show, action, camera, broll[], edit, sound_cue, humor_cue, transition,
   depends_on_real_result: bool, result_placeholder (text shown when true)}]. Narration never
   invents results, reactions, interviews or personal experiences.
6. Recording progress (owner I): `GET/POST /me/scripts/{script_id}/recording` with per-scene
   {status: todo|recorded|skipped, takes[{id, file_ref, note, at}], note}; scene content is read
   from the saved script version (never regenerated on read or export).
7. Skills (owner F): `app.skills.run(skill_name, inputs: dict, ctx) -> dict` executes a
   registered skill (validates input/output schema, records an execution row with version,
   duration, model, outcome). D/E/C may wrap their deterministic gates as skills via
   `app.skills.register(...)` once F's package exists; until merged, plain function calls are fine.
