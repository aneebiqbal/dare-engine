# Round 4 — agent B contracts (persona, competitors, playbook)

## Contract #1: `app.channel_profile.creative_brief(channel_id: str) -> dict`

This function never raises. On any failure it returns the same keys, empty. When encoded as
JSON (UTF-8), the brief is at most 2048 bytes; `persona._fit` trims the longest lists first.

```json
{
  "identity": "Making technology unexpectedly entertaining",
  "positioning": "Videos about AI, Video editing, Software engineering for curious viewers - ...",
  "audience_segments": ["General viewers who want to be entertained while learning"],
  "personality": ["curious", "humorous", "playful", "inventive", "surprising", "visual"],
  "humor_style": "Unexpected twists; Absurd situations taken seriously",
  "storytelling": ["An experiment diary: try, fail, adjust"],
  "formats": [{"name": "The Wrong Tool for the Job",
               "mechanism": "Give AI a job it was never meant to do, ...",
               "example_shape": "One-line absurd brief -> set-up on screen -> ..."}],
  "production_capabilities": ["Screen recording", "Voice-over only", "DaVinci Resolve", "Effort: Easy: one session at my desk"],
  "interests": ["AI", "Video editing", "..."],
  "dislikes": ["AI hype and doom"],
  "boundaries": ["No on-camera presenting"],
  "preferred_duration": "3 to 8 minutes",
  "language": "English",
  "narration_style": "Conversational and playful, with quick asides",
  "growth_objectives": ["Grow an audience"],
  "provenance": {"identity": "approved", "personality": "inferred", "interests": "confirmed"},
  "binding": ["identity", "interests", "humor_style"],
  "version": 7
}
```

- `provenance[field]` is one of `confirmed` (the creator said it), `inferred` (rule or model,
  a hint), `approved` (an inference the creator approved) or `edited` (the creator's own
  words).
- **Only confirmed, approved or edited fields are binding.** These are the fields listed in
  `binding`, the same ones whose `provenance` is `confirmed`, `approved` or `edited`. Every
  other field is a hint. To keep the brief within 2 KB, `persona._fit` drops the `binding`
  list before it drops a second signature format. Callers should use
  `persona.binding_fields(brief)`, which reads `binding` when it is present and falls back
  to `provenance`. A field the creator rejected is left out of the brief entirely (null or
  an empty list, and no provenance entry).
- `formats` holds up to three signature formats from the channel playbook; trimming keeps at
  least one, and usually two.

## HTTP (all require the signed-in channel owner; writes need the CSRF header)

| Method | Path | Body | Returns |
|---|---|---|---|
| GET | `/me/channels/{id}/persona` | | PersonaView: `fields[]` with `status`, `confidence`, `evidence[]`; `interview.questions[]` (at most 3); `history[]` |
| POST | `/me/channels/{id}/persona/answers` | `{answers: {qid: [values]}, skip: [qid]}` | PersonaView |
| POST | `/me/channels/{id}/persona/fields/{key}` | `{action: approve\|edit\|reject\|restore\|accept_suggestion, value?}` | PersonaView (new version) |
| POST | `/me/channels/{id}/persona/revert` | `{version}` | PersonaView (new version, copied from the earlier one) |
| POST | `/me/channels/{id}/persona/infer` | | PersonaView. Queues one model call on the paired device (kind `persona_inference`) |
| GET | `/me/channels/{id}/persona/brief` | | contract #1 |
| GET | `/me/channels/{id}/persona/history` | | `{items: [{version, change, at, by}]}` |
| GET | `/me/channels/{id}/competitors` | | `{profiles[], caveats[], origins[], limits}` |
| POST | `/me/channels/{id}/competitors/discover` | `{mode: live\|fixture}` | `{status, origin, units, calls, steps[], queries[], profiles[]}` |
| POST | `/me/channels/{id}/competitors/{pid}/dismiss` | `{restore?: bool}` | `{profiles[]}` |
| GET | `/me/channels/{id}/playbook` | | ChannelPlaybook: `signature_formats[]`, `storytelling[]`, `presentation[]`, `learned_principles[]` |

## Tables (migration 0088, additive)

- `channel_persona_state`: one row per channel holding the interview answers, the questions
  already asked and the state of the model call.
- `channel_persona_versions`: append-only persona versions; `fields` is
  `{key: {value, status, ...}}`.
- `competitor_profiles`: reference creators with their public videos and editorial profile.
  `origin` is `youtube_api`, `fixture` or `creator_added`.
- `channel_playbooks`: versioned per-channel playbooks.

## Web (agent H mounts these)

`import { PersonaWorkspace, PersonaReview, CompetitorProfiles, ChannelPlaybookView } from "@/components/persona";`

- `<PersonaWorkspace channelId allowFixtures? initialTab? />`: three tabs (Persona, Playbook,
  Reference creators) that are already wired together.
- `<PersonaReview channelId onChanged? compact? />`
- `<CompetitorProfiles channelId allowFixtures? onChanged? />`
- `<ChannelPlaybookView channelId refreshKey? />`

`ChannelStrategyPanel` (channel-strategy-panel.tsx) already renders `<PersonaWorkspace>` under
the strategy review. Fixtures are offered only when `NEXT_PUBLIC_ALLOW_FIXTURES=1`, and the
server refuses them unless dev auth is enabled.
