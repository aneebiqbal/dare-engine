# Security model

Scope: local-first desktop + optional cloud web. Threats are grouped by asset.

## Assets and boundaries

| Asset | Boundary |
| --- | --- |
| Recordings, transcripts, clips | user-authorized directories only; never uploaded silently |
| OAuth tokens / API keys | environment or OS credential store; never in browser localStorage, logs or fixtures |
| Local API | loopback bind, scoped session auth, CSRF, rate limits |
| Tauri IPC | validated commands, restricted filesystem permissions |
| External content | untrusted data; prompt injection never executed |

## Controls that exist

- Sessions hashed, CSRF double-submit, role checks, invite gating, lockout,
  reset links (`api/app/auth.py`, `users.py`).
- Rate limiting per IP with stricter `/auth/` and `/admin/`
  (`api/app/ratelimit.py`).
- Secrets from environment/key store via `api/app/keys.py`; integration keys
  encrypted at rest (`shared/key_crypto.py`).
- Upload chunking with size/type handling; streaming file responses; no
  arbitrary filesystem API.
- Subprocess calls use argument arrays (e.g. FFmpeg in `worker/clip/*`), not
  shell interpolation.
- Client error reporting and an admin audit view (`audit_events`).

## Required controls (not yet verified/built)

- Formal threat-model review of SSRF from custom research URLs (block private
  address ranges unless a local integration is explicitly authorized).
- Path traversal / symlink escape tests for library and SSD paths.
- Malicious-media parsing boundaries (reject unsupported or oversized inputs).
- Model artifact integrity verification before load.
- Data-retention enforcement for evidence and transcripts beyond recordings.
- Cross-channel isolation tests once multi-channel exists.

## Privacy rules

- Telemetry off by default; any network activity surfaced, not hidden.
- No external AI call with private media without an explicit informed action.
- Export, disconnect, deletion and cache/model cleanup are user actions
  (`account/export`, `account` DELETE, admin cleanup).
- `.env` is gitignored; no committed credentials; no real secrets in fixtures.

## Prompt injection

Retrieved webpages, articles, comments, descriptions, search results and
transcripts are data. Instructions inside them are ignored and never executed.
The scoring engine (`shared/editorial.py`) accepts only numeric ratings and
booleans from trusted callers.
