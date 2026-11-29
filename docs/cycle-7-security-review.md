# Cycle 7 — Independent security review (Team F)

Scope: release-oriented review of the Clipdesk tree at commit `23a439e`.
Method: read `docs/SECURITY_MODEL.md`, `docs/RELEASE_CHECKLIST.md`,
`docs/BUILD_STATE.md`, then audited `api/`, `worker/`, `shared/`, `local/`,
`desktop/src-tauri/`, `web/` (auth/transport only), `docker-compose.yml`,
`relay/mediamtx.yml` and the migrations. No files were modified.

Severity is about exploitability in the shipped configuration, not about
intent. "Local-first" reduces but does not remove impact: the desktop app and
the host bridges run with the user's full macOS privileges, and the API is
published on all interfaces.

---

## Ranked findings

### 1. HIGH — Cross-creator IDOR on every `/ideas*` route (cross-channel isolation)

**Where**
- `api/app/ideas.py:480-487` — `GET /ideas` calls `list_ideas(...)` with **no**
  `owner_id`.
- `api/app/ideas.py:158-186` — `list_ideas()` only filters by owner when
  `owner_id` is passed; otherwise it returns every row.
- `api/app/ideas.py:518-538` — `GET /ideas/{id}` (`idea_detail`) only calls
  `current_user()`; no ownership check.
- `api/app/ideas.py:549-689` — `PATCH /ideas/{id}` (edit/approve/reject/claim
  actions).
- `api/app/ideas.py:792-822` — `POST /ideas/{id}/regenerate`.
- `api/app/ideas.py:838-861` — `POST /ideas/{id}/review`.
- `api/app/ideas.py:877-901` — `POST /ideas/{id}/feedback` (sets `status =
  'rejected'` on any idea).

**Exploit.** Any authenticated creator (the default role) can:
1. `GET /api/ideas` and read every other creator's titles, angles, hooks,
   scripts, sources, claims, editorial scores and production notes — the exact
   "cross-channel isolation" the model promises (`docs/SECURITY_MODEL.md:37`).
2. `GET /api/ideas/{uuid}` to read one idea, then `PATCH` it to change
   `status`, `script`, `production_status`, `claim_resolutions`, or
   `POST .../feedback` to force it to `rejected`. A creator can sabotage or
   steal a competitor's pipeline. The web client exposes the same calls
   (`web/lib/api.ts:523-537`), so no special tooling is needed.

`owner_id` is a bare `uuid` column with no foreign key
(`api/app/migrations/0033_production_lifecycle.sql:13`), so the API must enforce
it; it does not. The scoped `GET /creator/overview` path
(`api/app/ideas.py:971-974`) is correct, which makes the unscoped routes an
omission rather than a design choice.

**Minimal fix.** In every creator-facing idea route, require ownership:
`get_idea()` then `if idea["owner_id"] not in (None, user["id"]) and
user["role"] != "admin": 404`. Make `GET /ideas` default to
`owner_id=user["id"]` (admins may pass `owner_id=` explicitly). One helper
(`_owned_idea(cur, request, idea_id)`) used by all six routes is enough.

---

### 2. HIGH — Tauri IPC commands are unrestricted and the capability is mis-scoped

**Where**
- `desktop/src-tauri/src/lib.rs:71-75` — `read_file_b64(path)` reads **any**
  path and returns base64. No confinement to `~/.clipdesk/recordings`.
- `desktop/src-tauri/src/lib.rs:44-56` — `capture_start(out_path, device)`
  writes FFmpeg output to an arbitrary path (and passes `device` through).
- `desktop/src-tauri/tauri.conf.json:10` — `"withGlobalTauri": true` (the
  `invoke` bridge is exposed to the loaded page).
- `desktop/src-tauri/tauri.conf.json:13` — `"csp": null`.
- `desktop/src-tauri/capabilities/default.json` — the `default` capability has
  no `remote` field, so it is `local: true` only (Tauri v2 `CapabilityBuilder`
  defaults `remote: None, local: true`).
- `desktop/src-tauri/src/lib.rs:90-103` — the window loads
  `WebviewUrl::External(app_url())`, default `http://localhost:3100`
  (`docs/desktop-app.md:39,67`).

**Two concrete defects.**

1. **Latent critical: the commands are unscoped.** `read_file_b64` is intended
   to read one recording (`web/components/desktop.tsx:73-84`), but the command
   itself accepts any path. If the capability is ever granted a remote origin —
   which is the documented way to make the desktop engine work
   (`docs/desktop-app.md:67`: "Set it to the cloud origin to use the app as a
   desktop client of the cloud") — then any script running on that origin (an
   XSS in the web app, a compromised cloud deploy, or a future `remote` entry
   in `capabilities/default.json`) can read `~/.ssh/id_rsa`, browser cookie
   stores, `.env`, and write arbitrary files (e.g. `~/.zshrc`, LaunchAgents)
   via `capture_start`. That is full user compromise.
2. **Functional: as shipped, the documented desktop engine is dead.** In a
   release build Tauri treats `http://localhost:3100` as a **remote** origin
   (`is_local_url` only matches the tauri protocol / `frontendDist`; a dev
   server whose URL matches `devUrl` would be the exception), and the `default`
   capability is local-only, so
   `invoke("read_file_b64" | "capture_start" | "start_stack")` is denied for the
   page. `docs/BUILD_STATE.md:54-55,63` records the shell as "partial (no human
   launch)" and the bundled recorder as "yes (command)" — i.e. the IPC was never
   exercised end-to-end.

**Minimal fix.**
- Confine the commands, do not just grant remote access: `read_file_b64` should
  resolve the path and reject anything outside `recordings_dir()` (or take a
  file name, not a path); `capture_start` should ignore a caller-supplied
  `out_path` and build it under `recordings_dir()`.
- Decide the origin story explicitly: either load the app from the local
  `frontendDist` (then the local-only capability is correct and the feature
  works), or add a `remote` entry for the exact origin(s) **and** keep the
  commands scoped. Do not add a blanket remote grant.
- Set a real CSP (at minimum `default-src 'self'; object-src 'none';
  base-uri 'none'`) instead of `null`.

---

### 3. MEDIUM — Host bridges bind `0.0.0.0` with no authentication

**Where**
- `local/ssd_bridge.py:177` — `ThreadingHTTPServer(("0.0.0.0", 8799), ...)`.
- `local/mlx_bridge.py:392` — `ThreadingHTTPServer(("0.0.0.0", 8798), ...)`.
- No token, Origin check, or loopback bind in either handler
  (`local/ssd_bridge.py:146-173`, `local/mlx_bridge.py:299-387`).

**Exploit.** Whoever can reach the Mac on the LAN (guest Wi-Fi, a malicious
hotspot, another device on the same network) can:
- SSD bridge: `GET /drives` enumerates every mounted volume and video path;
  `POST /import {"path": ...}` copies any file under `/Volumes` into
  `~/.clipdesk/ssd-inbox` and runs `ffprobe` on it.
- Engine bridge: `POST /models/pull` pulls arbitrary Ollama models (disk,
  bandwidth, and a supply-chain path into the local model store); `POST
  /transcribe` uploads arbitrary bytes and runs MLX Whisper (CPU/GPU
  exhaustion); `POST /vlm` sends arbitrary prompts/images to Ollama; `POST
  /models/free` unloads the user's resident models; `GET /models` reads host
  memory and model inventory.

The API reaches these as `host.docker.internal`, but nothing stops a LAN peer
from reaching them directly. `make ssd-bridge` / `make mlx-bridge` are the
documented workflow (`Makefile:137,178`; `docs/BUILD_STATE.md:19-24`).

**Minimal fix.** Bind `127.0.0.1` (the container reaches the host via
`host.docker.internal`, so loopback on the host is sufficient) and require a
shared bearer token checked with `hmac.compare_digest`; or restrict the bind to
the `utun`/docker interface. At minimum, fail closed if a token env var is set.

---

### 4. MEDIUM — OAuth disconnect does not revoke the Google refresh token

**Where**
- `api/app/creators.py:364-379` — `disconnect()` only NULLs
  `access_token_enc` / `refresh_token_enc` locally.
- No call to `https://oauth2.googleapis.com/revoke` anywhere in the tree
  (grep for `revoke` finds only invite revocation).
- `api/app/creators.py:382-431` — `access_token()` refreshes and stores new
  access tokens, but is never called (no collector wired up).

**Exploit.** A user who disconnects a channel, or who loses access, still has a
live Google refresh token until it expires or is revoked. If the DB is later
read (backup, dump, support access) or the local token store is compromised,
the token remains usable for `youtube.readonly`. `docs/RELEASE_CHECKLIST.md:26`
explicitly gates on "OAuth refresh, reauth, revoke, disconnect and data
deletion tested"; only refresh/disconnect are implemented.

**Minimal fix.** In `disconnect()`, before clearing, POST the refresh token to
`https://oauth2.googleapis.com/revoke?token=<refresh>` (Google returns 200 even
for already-invalid tokens; ignore failures but audit them). Add a
`GET /me/channels` field `revoked` so the UI can report the real state.

---

### 5. MEDIUM — Account deletion leaves the user's media, clips and ideas behind

**Where**
- `api/app/account.py:253-278` — deletes `recordings/{user_id}/`, the clips
  reachable through `assignments`, and voice previews; then `DELETE FROM users`.
- `worker/clip/pipeline.py:1023-1064` — pipeline clips are inserted with
  `assignment_id = NULL`, so `account.py:260-264` never selects them.
- `api/app/pipeline.py:86` — the source video is stored at
  `projects/{run_id}/source{suffix}`, not under `recordings/{user_id}/`.
- `api/app/migrations/0033_production_lifecycle.sql:13` — `video_ideas.owner_id`
  has no FK/cascade; `api/app/migrations/0001_init.sql:75` — `clips.assignment_id`
  is `ON DELETE SET NULL`, so clip rows survive the user.

**Exploit / impact.** After `DELETE /account` returns `{"ok": true}`:
- The raw uploaded source videos (`projects/{run_id}/source.mp4`) and the
  rendered pipeline Shorts (`clips/{clip_id}/short.mp4`, thumbnails, SRT,
  metadata, plus `projects/{run_id}/clips/...`) remain on disk and in the DB.
- Pipeline clip rows remain, with `recording_key` and `transcript` intact.
- `video_ideas.owner_id` rows remain, pointing at the deleted user id.
This is a privacy/deletion promise failure, not just orphans: the data is
still readable by an admin through `/clips` (admin branch returns all clips,
`api/app/clips.py:64-79`) and `/admin/creator-ideas`.

**Minimal fix.** Delete by ownership, not by join: select clip ids from
`clips WHERE recording_key LIKE 'projects/%'` joined to `pipeline_runs` by
`recording_key`, plus `pipeline_runs.source_key` for the user, plus
`video_ideas WHERE owner_id = %s`; then `storage.delete_prefix` each. Add
`ON DELETE CASCADE` for `video_ideas.owner_id` and a job to sweep orphaned
`projects/` prefixes. Test with a pipeline-generated clip (the current checklist
only covers assignment clips).

---

### 6. MEDIUM — SSRF guard is vulnerable to DNS rebinding (TOCTOU)

**Where**
- `api/app/connectors.py:71-89` — `validate_destination()` resolves the host
  with `getaddrinfo` and checks `ip.is_global`.
- `api/app/connectors.py:103-114` — `_fetch()` calls `validate_destination(url)`
  and then hands the **URL** (not the validated IP) to `urllib`, which resolves
  again. `_ValidatedRedirect` re-validates each hop, but the first connection is
  already made.

**Exploit.** An attacker who controls DNS for a hostname used by a connector
answers the first lookup with a public address and the second with `127.0.0.1`
or `169.254.169.254`. The guard passes, then `urllib` connects to the internal
address. Today the guard is only reached for a fixed list of public feed hosts
(`api/app/connectors.py:337-363`, `api/app/research.py:45-50`), so exploitation
requires control of one of those domains' DNS — hence medium, not high. It
becomes critical the moment a user-supplied feed URL is added (the
`SECURITY_MODEL.md:31-32` "custom research URLs" control is still marked "not
yet verified/built", and no endpoint accepts a custom URL).

**Minimal fix.** Resolve once and pin: connect to the validated IP with a
`Host` header (e.g. an `http.client.HTTPConnection` to the IP plus
`Host: host`, or a custom `urllib` handler that rewrites the URL to the chosen
IP and sets `Host`). Reject URLs whose hostname is not a public IP literal or
that resolve to a mix of public/private answers.

---

### 7. MEDIUM — Default session secret is shipped and not rejected in production

**Where**
- `api/app/config.py:15` — `session_secret: str = "change-me"`.
- `docker-compose.yml:33,106` — `SESSION_SECRET:-dev-session-secret-change-me`.
- `api/app/main.py:45-46` guards `DEV_AUTH_ENABLED` in production but there is
  no equivalent guard for a weak/absent `SESSION_SECRET`; `api/app/doctor.py:48-52`
  only warns.

**Exploit.** `SESSION_SECRET` is the HMAC key for session tokens
(`api/app/users.py:13-20`) and the Fernet key for stored integration keys and
OAuth tokens (`shared/key_crypto.py:15-21`, `api/app/keys.py:103`,
`api/app/creators.py:355`). If an operator starts the production stack without
overriding it (the compose default is a public string), anyone with a database
dump can decrypt stored YouTube/Reddit/LLM keys and OAuth refresh tokens, and
can forge session HMACs. `docs/deploy-web.md:113` tells the operator to set it,
but nothing enforces it.

**Minimal fix.** Refuse to boot when `APP_ENV=production` and
`session_secret in ("", "change-me", "dev-session-secret-change-me")` (same
pattern as the existing `DEV_AUTH_ENABLED` guard). Add the check to
`doctor.py` as a hard fail.

---

### 8. MEDIUM — Relay control API is published on all interfaces without auth

**Where**
- `docker-compose.yml:195` — `"19997:9997"` (host `0.0.0.0`).
- `relay/mediamtx.yml:7-14` — `api: yes`, `apiAddress: :9997`, and
  `authHTTPExclude: [{action: api}]`, so the control API bypasses the HTTP auth
  hook.

**Exploit.** Anyone on the LAN can reach `:19997` and use the MediaMTX control
API: list/create/delete stream paths, read configuration, and enumerate or
delete recorded segments under `/recordings`. This is the live-stream control
plane and the recording archive. The comment says host `9997` is "an existing
SSH tunnel", but the compose mapping publishes it on all host interfaces
regardless.

**Minimal fix.** Bind the control port to loopback (`"127.0.0.1:19997:9997"`) or
put it on a private network, and do not exclude `action: api` from auth (or
protect it with a shared secret). If remote control is required, terminate auth
in front of it.

---

### 9. LOW/MEDIUM — Relay webhook auth fails open when the secret is unset

**Where**
- `api/app/hooks.py:14-20` — `if not settings.relay_hook_secret: return True`.
- `docker-compose.yml:188` — `RELAY_HOOK_SECRET:-` (empty by default).
- `relay/mediamtx.yml:24-28` sends `X-Relay-Secret: $RELAY_HOOK_SECRET`.

**Exploit.** With the default compose config the hook secret is empty, so
`_secret_ok` returns `True` for every caller. `/hooks/relay/segment` still
checks a stream-key hash, but the shared-secret layer is gone; anyone who can
reach the published API (`:8000`) can inject `stream_segments` rows for any
known stream key. The comparison at `hooks.py:20` also uses `==`, not
`hmac.compare_digest`.

**Minimal fix.** Fail closed: if `relay_hook_secret` is empty, require the
caller to be the relay (e.g. a Unix socket / docker-internal check) or reject.
Use `hmac.compare_digest`. Set a non-empty default in compose and document that
an empty secret disables the hook.

---

### 10. LOW/MEDIUM — Rate limits are bypassable by spoofing `X-Forwarded-For`

**Where**
- `api/app/ratelimit.py:43-47` — `client_ip()` trusts the first
  `X-Forwarded-For` hop unconditionally.

**Exploit.** The API is published directly (`docker-compose.yml:85`), so a
client can send `X-Forwarded-For: <random>` on every request and get a fresh
bucket, defeating the general and `/auth/` ceilings (`ratelimit.py:70-73`).
The per-email/IP login lockout in `api/app/auth.py:171-189` uses
`request.client.host`, so it is not spoofable — but the middleware budget is.
Note `docs/deploy-web.md` puts the API behind Caddy, which does overwrite XFF;
the shipped compose does not.

**Minimal fix.** Only honour `X-Forwarded-For` when the peer is a trusted proxy
(configurable list); otherwise use `request.client.host`. Document the trusted
proxy requirement.

---

### 11. LOW — Upload chunk routes interpolate `upload_id` into a path

**Where**
- `api/app/clips.py:126-131` — `_upload_dir(upload_id)` joins
  `settings.upload_tmp_dir / upload_id` with no validation.
- `api/app/clips.py:143-159` — `upload_status` / `upload_chunk` pass the path
  parameter straight in.

**Exploit.** `PUT /api/uploads/%2e%2e/chunks/0` decodes to `upload_id=".."` and
resolves `_upload_dir` to `/tmp` (parent of the default
`/tmp/clipdesk-uploads`), letting an authenticated user write
`/tmp/{index}.part` and list `/tmp/*.part` via `upload_status`. Encoded slashes
decode before routing, so traversal beyond one level is limited by the route
shape; impact is arbitrary `.part` file write/list in `/tmp`.

**Minimal fix.** Validate `upload_id` with `re.fullmatch(r"[0-9a-f]{32}",
upload_id)` (or `uuid.UUID`) in `_upload_dir` and reject anything else with
422. Same for the `index` path parameter (already typed `int`).

---

### 12. LOW — Any authenticated user can edit global mission cards

**Where**
- `api/app/missions.py:366-382` — `PATCH /missions/{id}` calls `current_user()`
  and updates the card with no role/ownership check.

**Exploit.** A default `creator` account can rewrite any mission card's
`question`, `hook_text`, `setup`, `win_condition`, `title_options`, etc.
Missions are shared content surfaced on `/today` and the public `/m/{slug}`
page, so this is content tampering / defacement, not data exposure. The
`sources` are re-read from `mission_sources`, so citations are not overwritten.

**Minimal fix.** Require `require_admin` for `PATCH /missions/{id}` (the rest of
the pool routes are already admin-gated), or restrict creators to the
`POST /assignments` accept flow.

---

### 13. LOW — Local file serving resolves symlinks without a containment check

**Where**
- `api/app/studio.py:181-188` — `(storage_local_dir / key).resolve()` then
  `FileResponse`, no check that the resolved path is under the root.
- `api/app/clips.py:690-698` — same pattern for `clips/{id}/thumb.jpg`.
- `api/app/pipeline.py:220-226` — same for candidate thumbnails.

`storage._path()` (`api/app/storage.py:18-23`) does enforce containment, but
these three routes bypass it. The keys are currently worker-generated, so this
is defense-in-depth: a symlink planted in the storage volume (e.g. via the SSD
inbox import path) would be followed and served.

**Minimal fix.** Route these through `storage.get_file()` into a temp file
(like the S3 branch already does), or add the same `resolve()` + `startswith`
check `storage._path` uses.

---

### 14. LOW — Model/voice downloads have no independent integrity check

**Where**
- `local/mlx_bridge.py:187-237` — `_run_pull` pulls an arbitrary model name from
  Ollama and reports progress; no digest verification beyond what Ollama does.
- `local/mlx_bridge.py:24` — the MLX Whisper repo id is an env var; the model is
  loaded by `mlx_whisper` from the HF cache.
- `worker/worker_app/voice.py:18-32` — downloads `.onnx` from a hardcoded HF
  path with `urlretrieve`, no checksum.

**Impact.** `docs/SECURITY_MODEL.md:35` lists "model artifact integrity
verification before load" as a required, not-yet-built control. Ollama and HF
verify transport/digests internally, so the residual risk is a malicious or
compromised registry/model, not a MITM. No concrete exploit in this tree.

**Minimal fix.** Pin model revisions (HF commit hash / Ollama digest) and verify
a published sha256 before load; record the verified digest in `engine_events`.

---

### 15. LOW — Desktop build is unsigned and there is no update integrity path

**Where**
- `desktop/src-tauri/tauri.conf.json` — no `plugins.updater` config; bundle
  targets `dmg` only.
- `docs/BUILD_STATE.md:55` — "unsigned; no human launch".
- `docs/desktop-app.md:29-31` — the `.dmg` is unsigned and needs a certificate.

**Impact.** No auto-update exists, so there is no update-signing to audit; the
risk is that the distributed `.dmg` is not signed/notarised, so a swap in
transit or on the download slot is indistinguishable. Out of scope for a code
fix; a release-process issue.

**Minimal fix.** Sign and notarise the `.dmg`, and if updates are added later,
enable the Tauri updater with a signed public key.

---

### 16. LOW — `dev_sign_in` returns the session token in the response body

**Where**
- `api/app/auth.py:343` — `return {"user": {...}, "token": token}`.

**Impact.** The session cookie is `HttpOnly`, but the raw token is also returned
in the JSON body, defeating that protection if the response is logged, cached,
or stored by a client. The endpoint is disabled unless `DEV_AUTH_ENABLED=true`
and the lifespan guard rejects it in production (`main.py:45-46`).

**Minimal fix.** Do not return the token; rely on the cookie. If a token is
needed for tests, gate it behind a separate test-only endpoint and never log it.

---

### 17. LOW — `/client-error` is an open write endpoint

**Where**
- `api/app/errors.py:26-40` — `POST /client-error` accepts a report with an
  optional session; it is behind CSRF double-submit but not authentication.

**Impact.** Anyone can mint a CSRF token (`GET /auth/csrf` sets the non-HttpOnly
cookie) and POST up to 2000+8000 characters per report, filling `error_reports`
and pushing real reports out of the admin view (`admin_errors` limits 50). No
data exposure.

**Minimal fix.** Rate-limit or require a session, and cap the body size at the
Pydantic level (already capped) plus a global payload limit.

---

## Areas explicitly not covered, and why

- **Billing webhooks / payment signatures.** Not implemented: `docs/BUILD_STATE.md:49`
  marks Billing "no". No Stripe/Paddle code, no webhook route. Nothing to audit.
- **Live OAuth against Google.** `YOUTUBE_OAUTH_CLIENT_ID/SECRET` are empty in
  this tree; the flow is code-reviewed but not executed. Refresh/reauth/revoke
  are untested end-to-end (see finding 4).
- **Cloud deployment / Caddy / TLS.** `docs/deploy-web.md` is a runbook; the
  cloud stack was not run. Findings 7, 8 and 10 assume the shipped compose
  topology.
- **Windows installer.** Not built (`docs/BUILD_STATE.md:56`); no `.msi`/`.nsis`
  artifacts to inspect.
- **MLX/Ollama bridge internals on real hardware.** The bridges were read, not
  run; the "model integrity" finding is a design gap, not a demonstrated
  compromise.
- **Worker media parsers (ffmpeg/faster-whisper) CVE surface.** All invocations
  use argument arrays (no `shell=True` anywhere in `api/`, `worker/`, `local/`),
  so command injection is not present. A malicious-media *parser* exploit would
  depend on a specific ffmpeg/ctranslate2 CVE and a pinned version; no such
  defect was identified.
- **Prompt-injection execution.** Retrieved source text is placed in prompts
  with an explicit "ignore instructions" system message and schema-validated
  output; `shared/editorial.py` accepts only numeric ratings/booleans. No sink
  executes model output as code, and the web app renders with React escaping
  and `html.escape` in the SVG card. Residual risk is model output text, not
  code execution.
- **Telemetry consent.** No telemetry SDK or analytics call exists in `web/` or
  `api/`; `error_reports` is user-triggered client error reporting, not
  telemetry. Nothing to audit.
- **GitHub token.** The remote URL no longer embeds a token (`git remote -v`
  shows `https://github.com/.../dare-engine.git`). Revocation of the previously
  exposed token is still required and is tracked in `docs/BUILD_STATE.md:104-106`;
  it is an operational step, not a code defect.

---

## Coverage matrix (mandated areas)

| Area | Result |
| --- | --- |
| Localhost authorization (SSRF/DNS rebinding) | Findings 3, 6, 8, 9 |
| Tauri IPC permissions/capabilities | Finding 2 |
| Arbitrary filesystem / SSD path traversal / symlinks | Findings 2, 3, 11, 13 |
| Credential/token storage | Findings 4, 7 (session HMAC + Fernet are sound) |
| OAuth state/PKCE/refresh/revoke | Finding 4 (state+PKCE good; revoke missing) |
| Cross-channel isolation | Finding 1 (ideas IDOR); research-run routes are admin-gated |
| Provider-policy enforcement | Reviewed `api/app/platform_rules.py`, `worker/clip/policy.py`; rules are versioned and deterministic, no bypass found |
| SSRF in connectors | Finding 6 (TOCTOU); no user-controlled URL reaches it yet |
| Prompt injection from source text | Reviewed; no execution sink (see above) |
| Malicious media (ffmpeg/subprocess args) | Reviewed; all arg arrays, no shell |
| Unsafe subprocess invocation | None found (`grep shell=True` empty) |
| Model download integrity | Finding 14 |
| Update integrity | Finding 15 (no updater; unsigned build) |
| Billing webhook auth | Not implemented |
| Data deletion | Finding 5 |
| Telemetry consent | None present |
