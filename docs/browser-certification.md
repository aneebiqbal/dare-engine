# Browser certification

Executed with the in-app Chromium (OpenCode browser tools) against
`next dev` on port 3202, proxying the native API on 18000 and the isolated
`clipdesk_test` database. Signed in as a real admin created in the test DB.

## Journeys executed

| # | Journey | Result |
| --- | --- | --- |
| 1 | Launch `/create` | Pass, live workspace rendered |
| 2 | Sign in (email/password) | Pass, redirected to the app |
| 3 | Research execution + live progress | Pass; stage chips, counters, Cancel visible while a run moved plan -> retrieve -> ideate |
| 4 | Opportunity list + evidence links | Pass; ranked cards with source URLs |
| 5 | Open idea, inspect claims | Pass; claim warning "4 claim(s) still need correction" and editorial 14/100 shown |
| 6 | Edit script -> save new version | **Failed, root cause fixed** (see below) |
| 7 | Approve blocking / production transitions | Pending re-run after fix |
| 8 | Narrow viewport | Not run (browser tool has a fixed viewport) |

## Defects found by the browser run

1. **`/api/auth/csrf` 500 through the web proxy** when `API_URL` was unset: the
   Next proxy defaulted to `http://api:8000`. Fixed operationally by setting
   `API_URL`; documented in BUILD_STATE.
2. **Script edit returned HTTP 500**: `array_distinct(text[])` does not exist in
   PostgreSQL, and `edited_fields || %s` was bound as text instead of a text
   array. Fixed to `ARRAY(SELECT DISTINCT unnest(...))` with a list parameter.
3. **Legacy Cycle 3 scripts could not be edited** because `used_fact_ids` became
   required. Fixed: edits default the field to `[]` before validation.
4. **Hydration error #418 in the production `next start` build** while the dev
   server reported no console errors. Production build needs a clean
   `next start`/standalone re-test; recorded as an open P1.
5. **Model schema failures** (verbose rationale over `maxLength`) silently
   dropped every candidate and produced `partially_completed` runs. Fixed by
   relaxing schema limits and storing provider errors in `ai_usage.error`.

## Screenshots

Captured in the browser session: `/create` workspace with live research, idea
dialog with claim warning, script editor, production panel. The dialog
screenshot visibly showed the 500 error state before the fix.

## Not certified

- Reduced-motion and keyboard-only traversal were not exercised.
- 1280x800 / 1440x900 / 1920x1080 / narrow viewport matrix not automated.
- Clip Studio, Games library and Live workspace pages not re-certified.
