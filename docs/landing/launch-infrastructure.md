# Launch infrastructure

What sits behind the landing page's signup form and click counts. Verified
locally on 2026-12-05; **not deployed**.

## Endpoints

All three live in `api/app/launch.py`. The web app reaches them through its
same-origin proxy, so the browser calls `/api/launch/...`.

| Route | Auth | Purpose |
| --- | --- | --- |
| `POST /launch/signups` | none | Join the launch list |
| `POST /launch/events` | none | Bump one anonymous daily counter |
| `GET /admin/launch/summary` | platform admin | Counts only |

The two public routes are registered without the CSRF dependency (like the
relay hooks): an anonymous visitor has no CSRF cookie, and the routes carry no
session privilege to forge.

### `POST /launch/signups`

Body: `{"email": "...", "source": "hero", "website": ""}`.

| Response | When |
| --- | --- |
| `201 {"status":"ok"}` | a new address was stored |
| `200 {"status":"ok"}` | the address was already on the list, or the honeypot was filled |
| `422 invalid email` | the address is not plausible |
| `413 request too large` | body over 2 KB |
| `429` | more than 5 requests in 10 minutes from one address |
| `503 launch list is temporarily closed` | 2,000 new rows in the last 24 hours |
| `503 launch list is not open` | the kill switch is off |

New and duplicate addresses get the same body, so the endpoint does not reveal
who is on the list. `source` is a short `[a-z0-9_-]` token (default `landing`).
`website` is a honeypot field that people never see; a filled one is answered
normally and nothing is stored.

### `POST /launch/events`

Body: `{"name": "hero_get"}`. Always `204`. Only names in
`launch.EVENT_NAMES` are counted; anything else is dropped. A unit test fails if
the landing page emits a `data-track` name that is not in the list. The page
does not send events when the browser sets Do Not Track or Global Privacy
Control.

### `GET /admin/launch/summary`

```json
{
  "signups_total": 3,
  "signups_per_day": [{"day": "2026-12-05", "count": 3}],
  "events_today": {"hero_get": 2},
  "signup_enabled": true,
  "daily_cap": 2000
}
```

Sign in as a platform admin and open `/api/admin/launch/summary`. The API never
returns addresses. There is no CSV export: reading the list is a direct
database query by an operator (`SELECT email, created_at FROM launch_signups`),
which keeps address access out of the web surface.

## Data stored

Migration `0099_launch_signups.sql`, additive only.

| Table | Columns | Notes |
| --- | --- | --- |
| `launch_signups` | `id`, `email`, `email_norm` (unique), `source`, `created_at` | no IP address, no user agent, no referrer |
| `launch_event_counts` | `day`, `name`, `count` | aggregate; no visitor identifier |

The module does not log. The address is never written anywhere but its row.

## Limits

- Per address: 5 signup requests / 10 minutes, 60 events / minute, in addition
  to the API's general per-IP budget. The client address comes from the
  existing trusted-proxy logic (`ratelimit.client_ip`).
- The limits are per API process and in memory. With more than one API replica
  each replica keeps its own window.
- Global: 2,000 new signups per rolling 24 hours (`launch.DAILY_SIGNUP_CAP`).
  Raise it deliberately before a launch day that expects more.

## Kill switch

`LAUNCH_SIGNUP_ENABLED=false` in the API environment, then reload the API.
Signups return `503 launch list is not open`; the page shows that state and
points to GitHub instead. Event counting is unaffected.

## Applying in production

Do not deploy without authorisation. When authorised:

1. The API applies pending migrations at startup (`db.migrate()`), so `0099`
   is applied by the normal deploy: `VPS_SSH_KEY=~/.ssh/relay_vps
   scripts/deploy-pm2.sh` (backs up, syncs, rebuilds the web app, reloads PM2,
   health-checks, rolls back on failure).
2. Confirm: `POST /api/launch/signups` with a test address returns `201`, the
   same address again returns `200`, and `/api/admin/launch/summary` shows it.
3. Remove the test row.

Production is currently behind local on migrations (see `BUILD_STATE.md`);
`0099` applies after `0098` in the same start.

## Before enabling in production

- [ ] Privacy / GRC sign-off for collecting email addresses (a new class of
      personal data for this product). Until then set
      `LAUNCH_SIGNUP_ENABLED=false`.
- [ ] `/privacy` is still marked "Draft for legal review"; the launch-list
      section added there needs the same review.
- [ ] Decide who may query `launch_signups` and how the launch email is sent.
- [ ] Decide the retention date and who deletes the rows after the announcement.
- [ ] Set `NEXT_PUBLIC_CONTACT_EMAIL` (or keep GitHub issues) so removal
      requests have a real destination.
- [ ] Set `TRUSTED_PROXIES` correctly for the production proxy chain, or every
      visitor shares one rate-limit bucket.
- [ ] Raise `DAILY_SIGNUP_CAP` if launch-day volume could exceed 2,000.

## SEO routes

`web/app/sitemap.ts` and `web/app/robots.ts` use `SITE_URL`
(`NEXT_PUBLIC_SITE_URL`, default `https://clipdesk.bpulse.dev`). The sitemap
lists `/landing`, `/landing/film`, `/welcome`, `/privacy`, `/terms`; robots
disallows the signed-in application and `/api`.

## Tests

```sh
DATABASE_URL=postgresql://mac@127.0.0.1:5432/clipdesk_unit \
DATABASE_URL_DIRECT=$DATABASE_URL \
  .venv/bin/python -m pytest tests/unit/test_launch.py -q -p no:cacheprovider
```

The unit tests are hermetic (in-memory storage), like the rest of the suite.
The SQL was exercised separately against a throwaway PostgreSQL database with
all migrations applied from empty.
