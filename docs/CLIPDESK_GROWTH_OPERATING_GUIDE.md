# Clipdesk Growth Operating Guide

For Madiha (Digital Growth Specialist). Everything here is doable from the UI or
a campaign link. Engineering is only needed for the one-time items in section 6.

---

## 1. Where to work

| Surface | URL | Access |
|---|---|---|
| Growth dashboard | `https://clipdesk.bpulse.dev/admin/growth` | Admin |
| Landing page | `https://clipdesk.bpulse.dev/landing` | Anyone |
| Pricing | `https://clipdesk.bpulse.dev/pricing` | Anyone |
| Admin → Insight → Growth | same as Growth dashboard | Admin |

The Growth dashboard is under **Admin → Insight → Growth**.

---

## 2. What the dashboard shows

All numbers come from existing Clipdesk tables. Nothing is modelled or imported.

| Metric | Source | Meaning |
|---|---|---|
| Email signups | `launch_signups` | People who joined the landing list |
| Accounts | `users` | Accounts created |
| Activated users | `user_daily_usage` | Users with recorded activity |
| Activation rate | derived | Activated / accounts |
| Billing events | `billing_events` | Payment provider events, by type |
| Signups per day | `launch_signups` | Last 30 days |
| Active users per day | `user_daily_usage` | Distinct active users per day |
| Landing engagement | `launch_event_counts` | Anonymous click counters |

A dash or zero means the data has not been recorded.

---

## 3. Campaign links

The landing page and the app are served from one origin. Use UTM parameters on
any link you share:

```
https://clipdesk.bpulse.dev/landing?utm_source=youtube&utm_medium=community&utm_campaign=launch
```

`utm_source`, `utm_medium`, `utm_campaign`, `utm_content`, `utm_term` are all
supported by the backend's analytics intake. The landing click counters already
record pre-signup engagement; account creation is recorded in `users`.

---

## 4. Privacy

- The landing page counts **anonymous clicks only**. No cookies, no identifiers,
  no IP storage. Do Not Track and Global Privacy Control are honoured.
- The growth dashboard reads counts. It never returns an email address or a
  user identifier.
- Do not add third-party analytics without updating `/privacy` first.

---

## 5. SEO

- `/` redirects to `/landing`, so the marketing page owns the canonical URL and
  the two are never duplicate content.
- `robots.txt` allows `/landing`, `/landing/film`, `/pricing`, `/privacy`,
  `/terms`; it disallows the signed-in desk, the admin center and the share
  pages.
- `sitemap.xml` lists the five indexable pages.
- `/pricing`, `/privacy` and `/terms` each define their own title, description,
  canonical and social preview.

**Editing metadata:** Clipdesk's page metadata is defined in code
(`web/app/*/page.tsx`). Changing a title or description is a normal web deploy,
not a database edit. There is deliberately no CMS: the landing copy lives in
`web/components/landing/content.ts` and the section components, and a
database-backed editor is a recommended next step if daily edits are needed.

---

## 6. One-time setup (engineering / owner)

| Variable | Purpose |
|---|---|
| `NEXT_PUBLIC_SITE_URL` | Canonical origin for metadata, canonicals and sitemap |
| `NEXT_PUBLIC_REPO_URL` | Repository URL shown on the landing page |
| `NEXT_PUBLIC_COMMUNITY_URL` | Optional community link |
| `NEXT_PUBLIC_CONTACT_EMAIL` | Optional public contact address |
| `LAUNCH_SIGNUP_ENABLED` | Landing email list switch (keep off until launch) |

The Growth dashboard is a read-only endpoint (`GET /admin/growth/summary`) over
existing tables. No migration is required.

---

## 7. Checklist

1. Share a UTM link to `/landing`.
2. Check **Landing engagement** for clicks and **Signups per day** for emails.
3. Watch **Accounts** and **Activated users** for conversion and activation.
4. Check **Active users per day** for retention.
5. Check **Billing events** for revenue movement.
