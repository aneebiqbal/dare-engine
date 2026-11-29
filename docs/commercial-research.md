# Commercial research and sustainability (Cycle 7)

Verified 2026-11-29 from official pricing pages where marked; third-party
summaries are labelled as such. No billing is implemented or activated. Local
core capabilities remain free by design.

## Competitor facts (verified this cycle)

| Product | Entry paid price | Notes | Source |
| --- | --- | --- | --- |
| Opus Clip | $15/mo Starter (150 credits), $29/mo Pro (300 credits), free 60 credits | 1 credit ≈ 1 minute of source video; annual Pro ≈ $14.50/mo | official `opus.pro/pricing`; summaries 2026-11 |
| vidIQ | Boost $19/mo or $199/yr (~$16.58/mo); Max $39/mo annual | free tier includes 150 AI credits/mo | `vidiq.com/plans`, comparison pages |
| TubeBuddy | Pro $12/mo annual ($15 monthly); Legend $26.39/mo annual ($32.99 monthly) | channel SEO/tooling | `tubebuddy.com/pricing`, official blog |
| Descript | Hobbyist $16/mo annual ($24 monthly); Creator $24/mo annual ($35 monthly) | per-editor seats, AI credits metered | `descript.com/pricing`; 2026-11 summaries |
| CapCut | Free editor; Pro $19.99/mo or $179.99/yr | regional/in-app pricing varies; cloud AI credits | `capcut.com/pricing`; third-party 2026 comparisons |

Observation: incumbents meter **cloud processing** (credits/minutes), not local
compute. That is their cost structure, not an obligation for a local-first
product. Clipdesk's free core (local import, transcription, clip extraction,
review, export, profiles, local generation, independent connectors) maps to the
same creator value without charging for on-machine work.

## Open-source sustainability

Realistic pattern for local-first desktop software: free open-source core +
optional hosted services + support. Candidates researched:

| Provider | Model | Indicative fee (third-party 2026) | Fit |
| --- | --- | --- | --- |
| Paddle | merchant of record | ~5% + $0.50 | simplest tax/global compliance; higher fee |
| Lemon Squeezy | merchant of record | ~5% + $0.50 (migration announced; store closures reported for 2027) | was simple; continuity risk |
| Stripe + Stripe Tax / Managed Payments | processor (+MoR option) | ~2.9% + $0.30 (+0.7% Billing; Managed ~3.5–8.9%) | cheapest at scale; more compliance work |

Recommendation (not activated): keep billing provider-neutral in code. If a
provider is chosen later, a merchant of record removes tax/VAT administration
for a solo developer; Stripe is cheaper but makes Clipdesk the merchant of
record. Do not enable live charges without owner authorization.

## Provisional tiers (hypotheses, not offerings)

- **Community (free, local-first):** everything that runs on the creator's
  machine, including local model inference and exports. No Clipdesk account
  required for local media.
- **Creator Cloud (optional):** managed public trend collection, scheduled
  cloud research, cross-device sync of preferences/projects, optional managed
  inference. Convenience value, not access to local features.
- **Studio (optional teams):** shared production queues, approvals, editorial
  workspaces, permissions, audit history.
- **Business/self-hosted support:** deployment help, integrations, admin
  controls, support agreements.

No tier may disable privacy, security or platform policy gates. Pricing,
activation and checkout remain OFF until explicitly authorized.

## Unit economics (adjustable, no invented infrastructure prices)

See `scripts/unit_economics.py` for the reproducible model and outputs. Key
guardrails: local compute is paid by the user; cloud inference is opt-in;
public research is shared/cached so one brief can serve many creators; a local
creator who never enables cloud must cost the operator ~$0 marginal compute.
