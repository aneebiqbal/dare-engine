# Clipdesk conversion readiness audit (2026-12-07)

Public destinations verified live:

- Repository: https://github.com/aneebiqbal/dare-engine — public, MIT, 0 stars,
  1 fork, issues enabled, discussions disabled, release 0.1.0 macOS DMG
  (unsigned, not notarized).
- Product: https://clipdesk.bpulse.dev — live landing page; /signin reachable.

## What a visitor immediately understands

| Question | Where | State |
| --- | --- | --- |
| What Clipdesk does | README hero + "How it works"; landing 01-07 | Clear |
| Who it is for | Landing creator types (technology/educational/filmmaker) | Clear enough |
| Why it is different | Local-first models, open source, evidence-backed ideas | Clear |
| What currently works | README "What works today" honest table; landing capability labels | Clear, honestly labelled |
| How to install | README Quick start (`git clone`, `cp .env.example .env`, `make up`) | Clear; Docker required |
| Hardware requirements | Landing "What you need" (Apple Silicon; Intel runs app, not transcription; Windows not built) | Clear |
| Supported platforms | Landing + README status table | Clear |
| First video | Landing interactive demo; app dashboard journey | Adequate, could be more explicit |
| How to contribute | README Contributing + repo issues | Clear |

## Gaps found (ready-to-apply, not applied)

1. **Stale GitHub repository description.** It still reads like a gameplay clip
   engine ("turns any gameplay video into clips…"), which contradicts the
   current product. Launch kit already flags this.
   Suggested: `Open-source creative intelligence for YouTube creators. Research,
   original ideas, complete scripts and production plans, with AI running on
   your own Mac.`
   Suggested topics: `creator-tools`, `local-llm`, `youtube`, `self-hosted`,
   `ollama`, `open-source`, `video-editing`.
2. **No "your first video" numbered path in the README.** Add 5 steps:
   add a channel → pick an interest → Research → approve an idea → open the
   teleprompter / download the PDF.
3. **Sample deliverable is not linked from the README.** Point to
   `docs/screens/pdf/dossier-english-stored.pdf` and the certification
   screenshots, or embed one page image.
4. **Invite-only hosted beta wording** in the ledger is older than the live
   site, which shows sign-in; confirm before marketing the hosted app.
5. **No GitHub release exists.** `github.com/aneebiqbal/dare-engine/releases`
   says "There aren't any releases here", even though the repository carries
   `releases/Clipdesk_0.1.0_aarch64.dmg` and `web/releases/manifest.json`.
   Before launch, tag a release and point "Get Clipdesk" at it; our release
   announcement draft is stored on Video 1's production notes.

## Safe facts for campaign copy

- MIT, public repo; early engineering beta.
- Local models on Apple Silicon (Ollama/MLX); cloud optional.
- Keyless research works; YouTube discovery needs a free Data API key.
- Measured M3 Max / 27B: ~3.4 min to first idea, ~8.5 min to full script.
- Shorts cutter is Preview; vertical reframing Experimental; Windows not built.
- Never claim views, CTR, retention or revenue.
