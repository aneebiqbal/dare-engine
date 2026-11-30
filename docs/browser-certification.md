# Browser certification

Executed with the in-app Chromium (OpenCode browser tools) against a clean
`next dev` server on port 3202, proxying the native API on 18000 and the isolated
`clipdesk_test` database. Signed in as a real admin created in the test DB
(email/password), not a mock.

## Journeys executed and observed

| # | Journey | Result |
| --- | --- | --- |
| 1 | Launch `/create` | Pass; live workspace, topic picker, Research now |
| 2 | Sign in | Pass; redirected into the app |
| 3 | Research execution + live progress | Pass; stage chips, counters and Cancel rendered while a run moved through stages |
| 4 | Ranked opportunities + evidence | Pass; top card showed 4 cited sources, 25% evidenced, claim badges (UNSUPPORTED/SUPPORTED) |
| 5 | Open idea, inspect claims | Pass; "4 claim(s) still need correction or explicit acknowledgement", editorial 14/100, v1 |
| 6 | Edit script -> save new version | Pass after fix; badge changed to **V2**, toast "Saved" |
| 7 | Editorial review | Pass; model review returned (81 s, 16k model) and the advisory dimension panel rendered |
| 8 | Approval gate | Pass; approve blocked while unsupported claims remained; acknowledging allowed approval |
| 9 | Production panel | Pass; notes, checklist, per-platform title/description drafts rendered; status transitions available |
| 10 | Narrow viewport | Not run (browser tool viewport is fixed) |

Screenshots were captured in the session: workspace with live research, idea
dialog with claim warning, script editor (V2 saved), production panel.

## Defects found by the browser run (all fixed)

1. `PATCH /ideas/{id}` returned HTTP 500: `array_distinct(text[])` does not exist
   and the array parameter was bound as text. Fixed with
   `ARRAY(SELECT DISTINCT unnest(...))` and a list parameter.
2. Legacy Cycle 3 scripts could not be edited (`used_fact_ids` required). Fixed:
   edits default the field to `[]`.
3. Legacy scripts with three alternative hooks failed the tightened schema
   (`maxItems: 2`). Fixed to 5.
4. Model schema failures from verbose output silently produced zero-candidate
   runs. Fixed by removing string `maxLength` from LLM schemas (structure and
   array bounds remain) and storing provider errors in `ai_usage.error`.
5. `/api/auth/csrf` 500 through the web proxy when `API_URL` was unset (proxy
   defaulted to `http://api:8000`). Fixed operationally by setting `API_URL`.
6. The dev server's `.next` was corrupted by running a production build
   concurrently; a clean restart removed the hydration errors.

## Production `next start` certification (Cycle 5)

Built with `npm run build` (exit 0), then served with `next start` on port 3203
against the native API on 18000 and the isolated test database. Signed in as the
same real admin. The earlier React hydration error #418 did **not** reappear:
`/create` rendered server and client markup with an empty browser console.

Routes exercised in production mode, all with zero console errors and no failed
network requests observed: `/create`, `/today`, `/clips`, `/live`, `/results`,
`/history`, `/settings`, `/leaderboard`, `/admin`, `/admin/platform-rules`.
Opening the top opportunity rendered the idea dialog, hook, narrative, claim
badges and production panel without a hydration mismatch.

Also verified in production mode against the Cycle 5 backend: the "Applied
platform rules" panel renders statements and source URLs, and clicking
"Creator-supplied" on a flagged claim clears the blocking notice while the
claim keeps its **UNSUPPORTED** badge — acknowledgement never rewrites the
validation result. Zero console errors.

Not certified in production mode: the live research journey against the new
backend (the API process used for this pass predated the Cycle 5 retrieval and
claim-resolution changes), reduced motion, keyboard-only traversal and the
viewport matrix.

## Not certified

- Reduced-motion and keyboard-only traversal.
- 1280x800 / 1440x900 / 1920x1080 / narrow viewport matrix.
- Clip Studio, Games library and Live workspace pages.
- Light theme (the product ships one dark Editorial Graphite theme).
- Urdu RTL rendered captions (no owner media; see
  `docs/transcription-benchmarks.md`).
