# Product route audit

Generated from the live application router (217 method+path routes, 187 contract
paths). This is a surface inventory, not a judgement that every legacy surface
belongs in the primary navigation.

## Primary creator surfaces

| Surface | Routes | Purpose |
| --- | --- | --- |
| Director Today | `GET /director/today`, `POST /director/compare`, `GET /director/team` | One decision read: channels, leading opportunity, review queue, assignments, publish readiness, worker state |
| Creator workspace | `GET /creator/overview`, `GET /creator/my-work`, `/create` | What is worth creating; assigned work with production PDF |
| Channels | `GET/POST /me/channels`, `PUT /me/channels/{id}`, `/me/channels/{id}/versions/{kind}` | Planned and referenced channels, versioned persona/strategy |
| Reference channels | `GET/POST /me/channels/{id}/references`, `PATCH/DELETE …/{ref_id}`, `…/videos` | Competitor/peer/format references, saved videos |
| Opportunities | `GET /ideas`, `GET/PATCH /ideas/{id}`, `POST /ideas/{id}/feedback` | Inspect, edit, approve, reject |
| Research | `POST /admin/topics/{id}/research`, `GET /admin/research-runs[/{id}]`, `POST …/cancel`, `POST …/resume` | Durable topic research, quick/daily/deep |
| Deep research | `POST /ideas/{id}/deepen`, `GET /ideas/{id}/deepen`, `POST …/{run_id}/cancel` | Durable, async, versioned revision |
| Dossier + PDF | `GET /ideas/{id}/dossier`, `GET /ideas/{id}/pdf` | Ten-section dossier; version-bound Urdu-capable PDF |
| Assignment | `POST /ideas/{id}/assign`, `GET /director/team` | Director/editor assigns an approved opportunity |
| Review | `POST /ideas/{id}/production-review` | Approve / request changes / reject submitted production |
| Publishing | `GET /ideas/{id}/publishing`, `POST /ideas/{id}/publishing/record` | Package + honest manual publication record |
| Editorial | `POST /editorial/score`, `POST /editorial/lifecycle`, `GET /editorial/spec` | Canonical deterministic rubric |
| Platform rules | `GET /platform-rules`, `/admin/platform-rules` | Versioned, cited platform statements |

## Legacy / vertical surfaces (preserved, not primary)

Missions, games, pool, clips, studio, pipeline, calendar, long-form, live/OBS,
relay hooks, results, leaderboard, remote, admin system pages. Gaming is one
supported vertical; these remain functional and linked.

## Notes

- `POST /ideas/{id}/review` is the **editorial** review (advisory ratings).
  `POST /ideas/{id}/production-review` is the **production** decision. They were
  briefly ambiguous; the production route is now distinct.
- No duplicate method+path routes exist (verified against the live router).
- Contract and web types are regenerated from the router after each change.
