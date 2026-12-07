# Clipdesk official channel campaign scripts

Branch state: committed as `96d4f59` on `campaign/official-channel`, based on
`origin/main`. Held for a later fast-forward into `main` while another session's
uncommitted edits clear.

The exact scripts that created the official **Clipdesk** channel in production,
researched it, selected the three flagship experiments, stored their long-form
scripts, built the short-form briefs, resolved claims, approved the ideas and
verified the PDFs. Run order matters; each script is idempotent or dry-run by
default (`--apply` writes).

They were executed on the production host inside `/home/deploy/apps/dare-engine`:

```sh
cd /home/deploy/apps/dare-engine
PYTHONPATH=.pm2/py:api .venv/bin/python <script> [--apply]
```

Production data lives in the VPS PostgreSQL database (`.env`). The old Neon
project branch was archived on 2026-12-05; there is no live Neon database.

## Order

| # | Script | What it did |
| --- | --- | --- |
| 01 | `01_channel_setup.py` | Idempotently created the `Clipdesk` planned channel under `aneeb@bpulse.dev`, active persona, tagline, category/niches and exactly four interests. Demotes the accidental `@clipdesk` public reference. |
| 02 | `02_start_research.py` | Queued one `standard` research run per interest through `intelligence.start_topic_run` (real job queue). |
| 02b | `02b_fourth_interest_quick.py` | Optional ideas-only run for the fourth interest. It expired in the saturated queue; the interest remains configured. |
| 03 | `03_flagship_concepts.py` | Rewrote the three strongest candidates into the campaign experiments (titles, hooks, angles, promises, concept demonstrations) and queued durable `script_write.v2` jobs. |
| 03b | `03b_attach_v3_sources.py` | Attached stored open-source evidence to Video 3 so the daily selector stopped reporting “no evidence attached”. |
| 04 | `04_longform_scripts.py` | Stored creator-authored 6–10 minute versions (v3) through `ideas._store_version`: 6 beats, conditional `[RESULT]` slots, full package fields and three verbatim Shorts each. |
| 05 | `05_campaign_assets.py` | Wrote per-platform drafts (`platform_drafts`) and the production supplement in `production_notes`. |
| 05b | `05b_github_drafts.py` | Appended README demo + release announcement drafts to Video 1 notes. |
| 05c | `05c_title_alternatives.py` | Recorded three human title alternatives per video. |
| 05d | `05d_notes_cleanup.py` | Replaced placeholder lines and made Video 1’s third thumbnail specific. |
| 06 | `06_shorts_briefs.py` | Generated timestamped caption groups, emphasis words, edit rhythm and CTA notes from each saved Short. |
| ~~07~~ | ~~`07_approve.py`~~ | **Removed.** It approved the three flagships by direct SQL as the owner, which is not a creator approval. Approvals now happen only through the authenticated product surface; `tests/security/test_approval_write_guard.py` fails if a script writes approval state again. |
| 08 | `08_chapters.py` | Appended proposed chapters with planned start times and approval status. |
| 09 | `09_verify.py` | Printed readiness, claims, package state and platform-draft coverage. |
| 09b | `09b_pdf_smoke_test.py` | Rendered both PDF products in-process to prove they build. |

## Scripts deliberately not kept

Scratch attempts that informed the final path but wrote nothing:

- `clipdesk_instruct.py` / `clipdesk_instruct2.py` — live-run length guidance; superseded by 04.
- `clipdesk_resume.py`, `clipdesk_cancel4.py` — queue recovery during the saturation window.
- `clipdesk_rewrite.py` — model rewrite with length instructions; abandoned because the owner account hit `max_pending_inference_per_user = 20` and the plain writer emits ~1-minute scripts regardless of guidance. 04 replaced it.
- `clipdesk_package.py` — package fill helper; unnecessary once 04 supplied complete package fields.

## Results at time of writing

Channel `f1977dbc-67cc-4dca-8a55-9af3fd5cb583`; persona `1cf97e78-…`; four
interests; three approved ideas (v3, ready), each with 6 beats, three Shorts,
full package fields and no blocking claims. Evidence stored: 36 / 21 / 23 items
for the three researched topics. Breakthrough Pulse untouched.

Links and the conversion-readiness audit are in `docs/campaign/`.

## Reuse

- Change `EMAIL`, `CHANNEL_ID` and idea IDs at the top of each script before
  re-running elsewhere.
- `--apply` is required for every write script; without it they print the plan.
- Do not point two stacks at one database, and never restart the API while
  research jobs are live (see `RUN.md`).
