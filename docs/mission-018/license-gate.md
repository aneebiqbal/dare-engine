# Mission 018 — licence and provenance gate

**Status: GATE CLOSED to source reuse.** No Recordly or clip-agent code may be
copied or adapted into Clipdesk under the current licensing strategy. This is
not legal advice; it is the engineering reading of the licence texts.

## 1. The two licences

### Clipdesk — MIT

`LICENSE`, Copyright (c) 2026 Breakthrough Pulse. Permissive: the software may
be used, modified, sublicensed and distributed, including in proprietary
products, with the copyright notice retained.

### Recordly — AGPL-3.0

`LICENSE.md`, GNU Affero General Public License v3, Copyright (C) 2026
`webadderall`. The file adds a non-standard header (a "quick summary", a
no-Recordly-branding clause and a requirement to attribute Recordly in the UI
and repo) — permissible additional terms under §7(b).

Key clauses:

- **§5(c):** if you modify the Program, the whole work must be licensed under
  the AGPL.
- **§13 (network):**
  > "Notwithstanding any other provision of this License, if you modify the
  > Program, your modified version must prominently offer all users interacting
  > with it remotely through a computer network (if your version supports such
  > interaction) an opportunity to receive the Corresponding Source of your
  > version by providing access to the Corresponding Source from a network
  > server at no charge…"

### clip-agent — AGPL-3.0

`LICENSE.md` is byte-identical to Recordly v1.3.5-beta.2. It is a fork, not a
clean re-implementation, so it carries the same obligations. It adds no licence
file of its own.

## 2. Combined-work analysis

- **Copying** any Recordly `.ts/.swift/.cpp/.rs` file into Clipdesk is a
  derivative work under §5 → Clipdesk (or the combined work) must be AGPL.
- **Adapting** (porting logic, translating to Rust, "clean-room" from a diff) is
  also a derivative work if expression is taken. Only a genuine clean-room
  implementation from a written specification — with no access to upstream
  expression — is defensible, and even then the algorithm must not be copied.
- **Linking / bundling** an AGPL Electron app inside a Tauri shell would be
  distribution of a combined work → AGPL source disclosure.
- **Network:** if a Clipdesk derivative supports remote interaction (a hosted
  API, a web portal), §13 requires offering the Corresponding Source. Clipdesk
  already has a hosted web/API component, so this clause is live.
- **Process boundaries do not automatically resolve copyleft.** A separate
  helper process that shares data with an AGPL component is arguably a
  derivative/combined work; do not rely on "it's a subprocess".

## 3. What this means for the mandate

The mandate asks for a file-level classification with `BLOCKED BY LICENSE OR
DEPENDENCY` as an allowed outcome. That is the correct outcome for almost every
Recordly code row. The mandate also says:

- "Do not silently relicense Clipdesk." → **we do not.**
- "Obtain explicit owner authorization before any project-wide licensing
  change." → **not obtained; no change made.**
- "If direct reuse cannot be established as compatible with the owner's
  licensing strategy, complete a source-independent integration plan and
  implement independently achievable work." → **done** (`architecture-and-plan.md`
  and `api/app/camera.py`).

## 4. Required attribution if any upstream work is ever used

If the owner later authorizes AGPL or a commercial licence:

1. Keep the full Recordly `LICENSE.md` and copyright line in the distribution.
2. Keep `THIRD_PARTY_NOTICES.md` (OpenScreen MIT, Voom MIT, cursor licences).
3. Add the §7(b) attribution in the UI and repository.
4. Publish the Corresponding Source of the derivative (§5/§13).
5. Remove all Recordly/ClipAgent trademarks and branding (`TRADEMARKS.md`).
6. Do not ship Recordly wallpapers or community cursor packs (no licence /
   GPL).

## 5. Decision

| Question | Decision |
| --- | --- |
| Copy Recordly source? | **No** |
| Copy clip-agent MCP source? | **No** |
| Imitate algorithms/concepts? | Yes — clean-room, documented |
| Use permissive third-party deps? | Yes, with notices |
| Change Clipdesk licence? | **No**, not without owner authorization |
| Build a separate Electron shell? | **No** — duplicate shell + AGPL contamination |
| Integration target | Existing Tauri shell + `drafts.plan` |

**Owner action required:** choose one of (a) clean-room-only (current), (b)
relicense the combined product AGPL, or (c) negotiate a commercial Recordly
licence. Option (a) is the only one that keeps Clipdesk MIT and is the path this
session took.
