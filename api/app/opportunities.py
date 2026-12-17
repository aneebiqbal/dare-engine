"""Today's Best Opportunities: 5-6 cards per channel per day.

One bounded parent workflow (the daily pipeline's ``opportunities`` stage, or
"Generate" on Today) and independent child research per card:

    shared evidence pack  ->  ONE model call proposes ~7 premises across the
    playbook archetypes  ->  deterministic gates, coverage and repeat checks
    ->  a mixed, distinct slate of 5-6 cards (fewer only with a stated reason)
    ->  per card: research this / selected / all (a child topic run that
        reuses the stored evidence), find a different angle (one small model
        call), dismiss, save for later.

The pack reuses evidence already stored for the channel's approved (active)
interests in the last 14 days; nothing here retrieves anything. Every step is
database-only: in REMOTE_WORKER mode the model call is an inference job the
paired computer runs, and the slate is finished by whoever next looks at it
(the pipeline's parked parent, or GET). Nothing here predicts views.
"""
from __future__ import annotations

import datetime
import json
import uuid

from fastapi import APIRouter, HTTPException, Request

from . import creative, db, playbook
from .config import settings
from .users import audit, current_user

router = APIRouter()

KIND_SLATE = "opportunity_slate"
KIND_ANGLE = "opportunity_angle"
CARDS_MIN, CARDS_MAX = 5, 6
PROPOSE = 7                     # premises asked for; 5-6 survive on a good day
MAX_INTERESTS = 4               # interests in one pack
PER_INTEREST = 4                # evidence items per interest in the pack
SUMMARY_CHARS = 140
SLATE_WAIT_SECONDS = 900        # how long the computer may take to pick the call up
MAX_AVOID = 12
STATUSES = ("open", "saved", "dismissed", "researching", "reangling", "replaced")

SYSTEM = (
    "You are the creative editor of one YouTube channel. From dated evidence you "
    "propose fundamentally different videos this creator can realistically make. "
    "Cite evidence ids exactly. Never invent a source, statistic, quote, version "
    "number or personal experience, and never predict views. Return JSON only."
)

_CARD_PROPS = {
    "interest": {"type": "string"},
    "archetype": {"type": "string", "enum": list(playbook.ARCHETYPE_CODES)},
    "title": {"type": "string", "minLength": 8},
    "hook": {"type": "string"},
    "premise": {"type": "string"},
    "why_now": {"type": "string"},
    "why_care": {"type": "string"},
    "why_keep_watching": {"type": "string"},
    "demonstration": {"type": "string"},
    "payoff": {"type": "string"},
    "contribution": {"type": "string"},
    "thumbnail": {"type": "string"},
    "effort": {"type": "string", "enum": list(playbook.EFFORTS)},
    "source_ids": {"type": "array", "minItems": 1, "maxItems": 4,
                   "items": {"type": "string"}},
}
SLATE_SCHEMA = {
    "type": "object",
    "properties": {"opportunities": {
        "type": "array", "minItems": 1, "maxItems": PROPOSE,
        "items": {"type": "object", "properties": _CARD_PROPS,
                  "required": list(_CARD_PROPS)}}},
    "required": ["opportunities"],
}
ANGLE_SCHEMA = json.loads(json.dumps(SLATE_SCHEMA))
ANGLE_SCHEMA["properties"]["opportunities"]["maxItems"] = 2

CARD_FIELDS = (
    "Every field one short sentence:\n"
    "  interest: the letter of the interest\n"
    "  archetype: one code above\n"
    "  title: 8-14 words naming the specific subject and what happens to it; no "
    "guide, tutorial, explained, review, top N, N mistakes, how to, why X matters, "
    "what you need to know; never '<news item>: I try it'; no result or statistic\n"
    "  hook: the opening line; it opens the question, never states the conclusion\n"
    "  premise: the one idea a viewer remembers (why they click)\n"
    "  why_now: from a dated item ('this week' only for the last 7 days), or "
    "'evergreen'\n"
    "  why_care: who it is for and what they want\n"
    "  why_keep_watching: what unfolds that keeps them to the end\n"
    "  demonstration: the genuinely interesting thing that happens on screen\n"
    "  payoff: what the viewer sees at the end\n"
    "  contribution: what this creator adds that the existing videos above lack\n"
    "  thumbnail: one image that shows the tension, not the title's words\n"
    "  effort: quick (one session), moderate or heavy, for THIS creator\n"
    "  source_ids: the evidence ids it rests on\n"
)


def _now() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc)


def _days_old(stamp) -> float | None:
    return creative._days_old(stamp)


# --- the shared evidence pack ---------------------------------------------------

def _letters():
    return "abcdefghij"


def build_pack(interests: list[dict], evidence_by_interest: dict,
               prior: list | None = None, dismissed: list | None = None) -> dict:
    """The shared evidence every card may cite. Pure.

    ``interests``: [{id, label, topic_id}] (active only). ``evidence_by_
    interest[id]``: stored records, best first. Each interest gets a letter and
    at most ``PER_INTEREST`` items, ids ``a1``…; a bare link with no text is
    skipped."""
    out_interests, evidence, notes = [], [], []
    from . import connectors

    for letter, interest in zip(_letters(), interests[:MAX_INTERESTS]):
        records = list(evidence_by_interest.get(interest["id"]) or [])
        # Frustrations first, then the ranked pack. At most half the slots are
        # problems so a fact can still be cited. A wall of video titles cannot
        # fill the pack before a problem the model can build on.
        problems, facts, videos = [], [], []
        for record in records:
            if connectors.is_audience_problem(record):
                problems.append(record)
            elif (record.get("authority") or "") == "video" or \
                    str(record.get("provider") or "").lower() == "youtube":
                videos.append(record)
            else:
                facts.append(record)
        problem_slots = max(1, PER_INTEREST // 2)
        ordered = (problems[:problem_slots] + facts + videos
                   + problems[problem_slots:])
        items, audience = [], 0
        for record in ordered:
            title = str(record.get("title") or "").strip()
            summary = str(record.get("summary") or "").strip()
            if title.lower().startswith(("http://", "https://")):
                # A Reddit thread's slug is its question; a bare post link
                # tells the model nothing it can cite honestly.
                slug = creative._slug(title)
                title = f"Thread: {slug}" if len(slug.split()) >= 3 else ""
            if not title and not summary:
                continue
            authority = record.get("authority") or "news"
            if authority in ("video", "social"):
                # What audiences already watch is coverage, not fact; keep
                # room for the factual items ranked above it.
                if audience >= PER_INTEREST - 1 and len(records) > PER_INTEREST:
                    continue
                audience += 1
            n = len(items) + 1
            items.append({
                "id": f"{letter}{n}", "interest": letter, "authority": authority,
                "title": title[:160],
                "url": record.get("source_url") or record.get("url"),
                "provider": record.get("provider"),
                "published_at": record.get("published_at"),
                "summary": " ".join(str(record.get("summary") or "").split())[:SUMMARY_CHARS],
            })
            if len(items) >= PER_INTEREST:
                break
        # A shopping roundup or an item sharing no word with the interest
        # cannot anchor a card (the repeated "Cyber Monday" premise).
        off = {o["id"] for o in creative.off_topic_evidence(items, interest["label"])}
        items = [i for i in items if i["id"] not in off]
        for n, item in enumerate(items, 1):
            item["id"] = f"{letter}{n}"
        if not items:
            notes.append(f"'{interest['label']}' has no stored evidence from the last "
                         "14 days; research it to include it")
        out_interests.append({"letter": letter, "id": interest["id"],
                              "label": interest["label"],
                              "topic_id": interest.get("topic_id"),
                              "evidence_ids": [i["id"] for i in items]})
        evidence += items
    avoid = []
    for item in list(prior or []) + list(dismissed or []):
        title = (item.get("title") if isinstance(item, dict) else item) or ""
        title = " ".join(str(title).split())[:90]
        if title and title not in avoid:
            avoid.append(title)
    return {"interests": out_interests, "evidence": evidence,
            "avoid": avoid[:MAX_AVOID], "notes": notes}


def slate_prompt(pack: dict, creator_lines: str = "", propose: int = PROPOSE,
                 focus: dict | None = None) -> str:
    """The one ideation prompt for a slate (or, with ``focus``, for a
    different angle on one card)."""
    shown = [{"id": e["id"], "authority": e["authority"], "title": e["title"],
              "date": str(e.get("published_at") or "")[:10] or None,
              "summary": e["summary"]} for e in pack["evidence"]]
    parts = [creator_lines.strip()] if creator_lines.strip() else []
    parts.append("Approved interests:\n" + "\n".join(
        f"  {i['letter']}: {i['label']}" for i in pack["interests"]))
    parts.append("Evidence (cite ids exactly; do not copy titles; `video` and "
                 "`social` items show what already exists):\n"
                 + json.dumps(shown, ensure_ascii=False))
    if pack.get("avoid"):
        parts.append("Already made, proposed or dismissed for this channel; do not "
                     "repeat or reword:\n" + "\n".join(f"- {t}" for t in pack["avoid"]))
    parts.append("Archetypes:\n" + playbook.archetype_brief())
    if focus:
        parts.append(
            "Find a DIFFERENT angle on this opportunity: same interest, a different "
            f"archetype than {focus.get('archetype')}, a different question and "
            f"demonstration.\nCurrent: {focus.get('title')} — {focus.get('premise')}\n"
            f"Propose {propose}.")
    else:
        parts.append(
            f"Propose {propose} opportunities for today, each a DIFFERENT archetype, "
            "spread across the interests (at most two per interest), at least two "
            "quick to make. Start from an audience frustration when the evidence "
            "has one. A video title, changelog, or technical article is not the "
            "video. Prefer an entertaining premise a stranger understands in one "
            "sentence. Use a test or comparison only when its result is unknown "
            "and is the point; never do a long task twice to compare.")
    parts.append(CARD_FIELDS + "Never state a result as if it already happened. "
                 "Never pad: return fewer when the evidence supports fewer.")
    return "\n\n".join(parts)


# --- assessing proposed cards -------------------------------------------------------

def _as_candidate(raw: dict, pack: dict) -> dict:
    """A proposed card in the shape the creative gates read."""
    known = {e["id"]: e for e in pack["evidence"]}
    cited = [i for i in raw.get("source_ids") or [] if i in known]
    refs = [{**known[i], "source_url": known[i].get("url")} for i in cited]
    concept = {
        "premise": raw.get("premise"), "demonstration": raw.get("demonstration"),
        "visible_result": raw.get("payoff"), "audience_problem": raw.get("why_care"),
        "unique_contribution": raw.get("contribution"), "archetype": raw.get("archetype"),
        "why_keep_watching": raw.get("why_keep_watching"), "effort": raw.get("effort"),
        "experiment_status": "PROPOSED_EXPERIMENT",
    }
    return {"title": raw.get("title"), "hook": raw.get("hook"),
            "angle": raw.get("archetype"), "promise": raw.get("payoff"),
            "audience": raw.get("why_care"), "why_now": raw.get("why_now"),
            "concept": concept, "sources": [r["url"] for r in refs if r.get("url")],
            "evidence_refs": refs, "interest": raw.get("interest"),
            "thumbnail": raw.get("thumbnail")}


def same_family(a: dict, b: dict, topic: str | None = None) -> str | None:
    """Two cards that are one video: same direction at concept level, or the
    same archetype on the same evidence with a close premise, or the same
    hook. Returns the reason, or None."""
    sim = creative.concept_similarity(a, b, topic=topic)
    if sim["same_direction"]:
        return f"the same video as '{b.get('title')}' (similarity {sim['similarity']})"
    ev_a = {r.get("id") for r in a.get("evidence_refs") or []}
    ev_b = {r.get("id") for r in b.get("evidence_refs") or []}
    same_arch = (a.get("concept") or {}).get("archetype") == (b.get("concept") or {}).get("archetype")
    if same_arch and ev_a and ev_a == ev_b and sim["similarity"] >= creative.CLOSE_VARIANT:
        return f"a variant of '{b.get('title')}' (same archetype and evidence)"
    hook_a = " ".join(str(a.get("hook") or "").lower().split()[:7])
    hook_b = " ".join(str(b.get("hook") or "").lower().split()[:7])
    if hook_a and len(hook_a) > 20 and hook_a == hook_b and ev_a & ev_b:
        return f"opens exactly like '{b.get('title')}'"
    return None


def missing_fields(candidate: dict) -> list[str]:
    """Required card fields the proposal does not actually contain.

    The model schema marks them required, but an empty string still passes.
    ``hook`` is the central question: the line that opens what the video asks.
    """
    concept = candidate.get("concept") if isinstance(candidate.get("concept"), dict) else {}
    title = str(candidate.get("title") or "").strip()
    question = str(candidate.get("hook") or concept.get("central_question") or "").strip()
    why_now = str(candidate.get("why_now") or "").strip()
    premise = str(concept.get("premise") or candidate.get("premise") or "").strip()
    gaps = []
    if len(title) < 8:
        gaps.append("title")
    if len(question) < 8:
        gaps.append("central_question")
    if len(why_now) < 4:
        gaps.append("why_now")
    if len(premise) < 8:
        gaps.append("premise")
    return gaps


def slate_outcome(picked: int, assessed: int, reason_fewer: str | None) -> tuple[str, str]:
    """(state, detail). Zero qualified cards is a failed day, not a finished one.

    Fewer than five is still done when ``reason_fewer`` says why: the day aims
    for 5-6 and does not pad.
    """
    if picked <= 0:
        return "failed", reason_fewer or (
            f"0 differentiated opportunities out of {assessed} proposed")
    noun = "opportunity" if picked == 1 else "opportunities"
    return "done", f"{picked} {noun} from {assessed} proposed"


def _interest_of(candidate: dict, pack: dict) -> dict | None:
    letter = str(candidate.get("interest") or "").strip().lower()[:1]
    by_letter = {i["letter"]: i for i in pack["interests"]}
    if letter in by_letter:
        return by_letter[letter]
    for ref in candidate.get("evidence_refs") or []:
        if ref.get("interest") in by_letter:
            return by_letter[ref["interest"]]
    return None


def assess(raw_cards: list[dict], pack: dict, creator: dict | None = None,
           prior: list | None = None) -> list[dict]:
    """Every proposed card with its verdict, scores and reasons. Deterministic."""
    from . import qualification

    records = [{**e, "source_url": e.get("url")} for e in pack["evidence"]]
    out = []
    for index, raw in enumerate(raw_cards or []):
        cand = _as_candidate(raw, pack)
        interest = _interest_of(cand, pack)
        topic = interest["label"] if interest else None
        gaps = missing_fields(cand)
        if gaps:
            out.append({
                "index": index, "candidate": cand, "interest": interest,
                "verdict": "REJECT", "codes": [f"missing_{g}" for g in gaps],
                "gates": [], "fixes": [], "suggested_title": None,
                "scores": {}, "score_reasons": {}, "score": 0,
                "effort": {"effort": "moderate", "difficulty": "moderate",
                           "recording": "", "reasons": [], "needs": []},
                "archetype": raw.get("archetype"), "mix": None, "newest_days": None,
                "lenses": [], "new_direction": True, "closest": None,
                "reasons": [f"missing {', '.join(gaps)}"],
            })
            continue
        reasons: list[str] = []
        gates = [g for g in qualification.hard_gates(cand, creator, records)
                 if g not in ("missing_audience", "missing_audience_value")]
        if not cand["evidence_refs"]:
            gates.append("fabricated_evidence")
        # Facts need a factual source; a craft concept rests on what viewers
        # ask (Creative Playbook, P19/P21).
        if cand["evidence_refs"] and playbook.is_factual(cand) and not any(
                r.get("authority") in ("official", "authoritative", "news")
                for r in cand["evidence_refs"]):
            gates.append("video_only_evidence")
        tri = creative.triage(cand, records, gates)
        findings = creative.explain_defects(cand, records)
        lenses = creative.opportunity_lenses(cand, records)
        scores = creative.quality_scores(cand, records, creator, None, lenses, findings)
        direction = creative.is_new_direction(cand, prior or [], topic) if prior else {
            "new_direction": True, "closest": [], "reasons": []}
        effort = playbook.estimate_effort(cand, creator, topic)
        total = sum(s["score"] for s in scores.values())
        total += 1 if effort["effort"] == "quick" else (-1 if effort["effort"] == "heavy" else 0)
        total += 1 if any(l["evidence_ids"] for l in lenses) else 0
        total -= playbook.entertainment_format_penalty(
            cand, creator, defects=set(tri["codes"]))
        newest = min((d for d in (_days_old(r.get("published_at"))
                                  for r in cand["evidence_refs"]) if d is not None),
                     default=None)
        if tri["verdict"] == "REJECT":
            reasons.append("rejected: " + "; ".join(
                (tri["fixes"] or [", ".join(tri["codes"] + tri["gates"])])[:2]))
        if not direction["new_direction"]:
            reasons.append(direction["reasons"][0])
        out.append({
            "index": index, "candidate": cand, "interest": interest,
            "verdict": tri["verdict"], "codes": tri["codes"], "gates": tri["gates"],
            "fixes": tri["fixes"], "suggested_title": tri.get("suggested_title"),
            "scores": {k: v["score"] for k, v in scores.items()},
            "score_reasons": {k: v["reasons"][:2] for k, v in scores.items()},
            "score": total, "effort": effort,
            "archetype": playbook.archetype_of(cand),
            "mix": playbook.card_mix(cand, newest), "newest_days": newest,
            "lenses": [l["lens"] for l in lenses],
            "new_direction": direction["new_direction"],
            "closest": (direction.get("closest") or [{}])[0].get("title"),
            "reasons": reasons,
        })
    return out


def select(assessed: list[dict], limit: int = CARDS_MAX,
           minimum: int = CARDS_MIN) -> tuple[list[dict], list[dict], str | None]:
    """(picked, dropped, reason_fewer). Pure.

    REJECT and repeats of the channel's earlier ideas are dropped; one card per
    video family; at most two per interest and one per archetype while others
    are available; each part of the mix (high curiosity, easy educational,
    timely, investigation, evergreen) filled once before the rest by score.
    Never padded: fewer than ``minimum`` comes with its reason."""
    tier = {"ACCEPT": 0, "FIXABLE": 1, "REJECT": 2}
    dropped, viable = [], []
    for entry in assessed:
        if entry["verdict"] == "REJECT":
            dropped.append({**entry, "dropped": "failed the creative gates: "
                            + ", ".join((entry["codes"] + entry["gates"])[:4])})
        elif not entry["new_direction"]:
            dropped.append({**entry, "dropped": f"repeats the channel's idea "
                            f"'{entry.get('closest')}'"})
        else:
            viable.append(entry)
    viable.sort(key=lambda e: (tier[e["verdict"]], -e["score"], e["index"]))
    distinct: list[dict] = []
    for entry in viable:
        topic = (entry.get("interest") or {}).get("label")
        twin = next((same_family(entry["candidate"], k["candidate"], topic)
                     for k in distinct
                     if same_family(entry["candidate"], k["candidate"], topic)), None)
        if twin:
            dropped.append({**entry, "dropped": twin})
        else:
            distinct.append(entry)

    picked: list[dict] = []

    def room(entry, strict: bool) -> bool:
        key = (entry.get("interest") or {}).get("id")
        if sum(1 for p in picked if (p.get("interest") or {}).get("id") == key) >= 2 and strict:
            return False
        if strict and entry["archetype"] and any(p["archetype"] == entry["archetype"]
                                                 for p in picked):
            return False
        return True

    for mix in playbook.MIX_CLASSES:                       # one of each part of the mix
        best = next((e for e in distinct if e["mix"] == mix and e not in picked
                     and room(e, True)), None)
        if best and len(picked) < limit:
            picked.append(best)
    for strict in (True, False):                           # then by score
        for entry in distinct:
            if len(picked) >= limit:
                break
            if entry not in picked and room(entry, strict):
                picked.append(entry)
    picked.sort(key=lambda e: (tier[e["verdict"]], -e["score"], e["index"]))
    for entry in distinct:
        if entry not in picked:
            dropped.append({**entry, "dropped": f"ranked below the top {limit}"})
    reason = None
    if len(picked) < minimum:
        counts: dict[str, int] = {}
        for d in dropped:
            text = d["dropped"]
            key = ("failed the creative gates" if text.startswith("failed") else
                   "repeated an earlier idea" if text.startswith("repeats") else
                   "ranked lower" if text.startswith("ranked") else
                   "were the same video as a stronger card")
            counts[key] = counts.get(key, 0) + 1
        why = "; ".join(f"{n} {k}" for k, n in counts.items()) or "the model proposed fewer"
        reason = (f"{len(picked)} distinct, producible opportunit"
                  f"{'y' if len(picked) == 1 else 'ies'} out of {len(assessed)} proposed "
                  f"({why}). Fewer is honest: the rest were weak or the same video.")
    return picked, dropped, reason


def card(entry: dict, pack: dict) -> dict:
    """The creator-facing card for one picked entry."""
    cand = entry["candidate"]
    concept = cand["concept"]
    title = cand.get("title") or ""
    if entry["verdict"] == "FIXABLE" and entry.get("suggested_title"):
        title = entry["suggested_title"]
    evidence = [{"id": r.get("id"), "title": r.get("title"), "url": r.get("url"),
                 "provider": r.get("provider"), "authority": r.get("authority"),
                 "published_at": r.get("published_at")} for r in cand["evidence_refs"]]
    existing = [e for e in pack["evidence"] if e.get("authority") == "video"
                and e.get("interest") == (entry.get("interest") or {}).get("letter")]
    effort = entry["effort"]
    arche = playbook.ARCHETYPES.get(entry["archetype"] or "", {})
    quick = effort["effort"] == "quick"
    return {
        "working_title": title,
        "original_title": cand.get("title") if title != cand.get("title") else None,
        "premise": concept.get("premise"),
        "hook": cand.get("hook"),
        "central_question": cand.get("hook"),
        "why_now": cand.get("why_now"),
        "why_care": concept.get("audience_problem"),
        "why_keep_watching": concept.get("why_keep_watching"),
        "demonstration": concept.get("demonstration"),
        "payoff": concept.get("visible_result"),
        "original_contribution": concept.get("unique_contribution"),
        "thumbnail_direction": cand.get("thumbnail"),
        "evidence": evidence,
        "existing_coverage": [{"title": e["title"], "url": e.get("url"),
                               "published_at": e.get("published_at")} for e in existing[:3]],
        "newest_evidence_days": (round(entry["newest_days"], 1)
                                 if entry.get("newest_days") is not None else None),
        "archetype": entry["archetype"], "archetype_name": arche.get("name"),
        "mix": entry["mix"], "mix_label": playbook.MIX_LABEL.get(entry["mix"]),
        "interest": (entry.get("interest") or {}).get("label"),
        "production_difficulty": effort["difficulty"],
        "recording_effort": effort["recording"],
        "effort_reasons": effort["reasons"],
        "needs": effort["needs"],
        "next_action": ("Research this to get a full script, then record it in one "
                        "session" if quick else
                        "Research this to get a script and a recording plan"),
        "assessment": {"verdict": entry["verdict"], "codes": entry["codes"],
                       "gates": entry["gates"], "fixes": entry["fixes"][:3],
                       "scores": entry["scores"], "score": entry["score"],
                       "lenses": entry["lenses"],
                       "playbook_version": playbook.PLAYBOOK_VERSION},
    }


# --- persistence -------------------------------------------------------------------

_SLATE_COLS = ("id", "channel_id", "user_id", "report_id", "slate_date", "state",
               "inference_job_id", "playbook_version", "pack", "stats", "detail",
               "reason_fewer", "created_at", "updated_at", "finished_at")
_CARD_COLS = ("id", "slate_id", "channel_id", "interest_id", "topic_id", "rank",
              "archetype", "mix", "card", "status", "run_id", "angle_job_id",
              "replaced_by", "created_at", "updated_at")


def _iso(v):
    return v.isoformat() if hasattr(v, "isoformat") else v


def _slate_row(r) -> dict:
    out = dict(zip(_SLATE_COLS, r))
    for k in ("id", "channel_id", "user_id", "report_id", "inference_job_id"):
        out[k] = str(out[k]) if out.get(k) else None
    for k in ("slate_date", "created_at", "updated_at", "finished_at"):
        out[k] = _iso(out.get(k))
    for k in ("pack", "stats"):
        if isinstance(out.get(k), str):
            out[k] = json.loads(out[k])
        out[k] = out.get(k) or {}
    return out


def _card_row(r) -> dict:
    out = dict(zip(_CARD_COLS, r))
    for k in ("id", "slate_id", "channel_id", "interest_id", "topic_id", "run_id",
              "angle_job_id", "replaced_by"):
        out[k] = str(out[k]) if out.get(k) else None
    for k in ("created_at", "updated_at"):
        out[k] = _iso(out.get(k))
    if isinstance(out.get("card"), str):
        out["card"] = json.loads(out["card"])
    return out


def load_slate(slate_id: str) -> dict | None:
    rows = db.read(f"SELECT {', '.join(_SLATE_COLS)} FROM opportunity_slates WHERE id = %s",
                   (slate_id,))
    return _slate_row(rows[0]) if rows else None


def latest_slate(channel_id: str) -> dict | None:
    rows = db.read(f"SELECT {', '.join(_SLATE_COLS)} FROM opportunity_slates "
                   "WHERE channel_id = %s ORDER BY created_at DESC LIMIT 1", (channel_id,))
    return _slate_row(rows[0]) if rows else None


def cards_for(slate_id: str) -> list[dict]:
    rows = db.read(f"SELECT {', '.join(_CARD_COLS)} FROM channel_opportunities "
                   "WHERE slate_id = %s ORDER BY rank, created_at", (slate_id,))
    return [_card_row(r) for r in rows]


def saved_cards(channel_id: str, limit: int = 20) -> list[dict]:
    rows = db.read(f"SELECT {', '.join(_CARD_COLS)} FROM channel_opportunities "
                   "WHERE channel_id = %s AND status = 'saved' ORDER BY updated_at DESC "
                   "LIMIT %s", (channel_id, limit))
    return [_card_row(r) for r in rows]


def _update_slate(slate_id: str, **fields) -> None:
    cols = ", ".join(f"{k} = %s" for k in fields)
    values = [json.dumps(v, default=str) if k in ("pack", "stats") else v
              for k, v in fields.items()]
    db.write_one(f"UPDATE opportunity_slates SET {cols}, updated_at = now() WHERE id = %s",
                 (*values, slate_id))


# --- inputs from the channel -----------------------------------------------------------

def _interests(channel_id: str) -> list[dict]:
    from . import channel_research

    return [i for i in channel_research._list(channel_id, only_active=True)]


def _evidence_for(user: dict, interest: dict) -> list[dict]:
    """Stored, recent evidence for one interest (shared with its topic runs)."""
    from . import intelligence

    if not interest.get("topic_id"):
        return []
    topic = intelligence.get_topic(interest["topic_id"]) or {"name": interest["label"]}
    records = intelligence.recent_evidence(interest["topic_id"], topic.get("name")
                                           or interest["label"], user["id"], topic=topic)
    return intelligence.rank_evidence(topic, records)


def _dismissed(channel_id: str) -> list[dict]:
    rows = db.read("SELECT card->>'working_title' FROM channel_opportunities "
                   "WHERE channel_id = %s AND status IN ('dismissed', 'replaced') "
                   "AND updated_at > now() - interval '14 days' "
                   "ORDER BY updated_at DESC LIMIT 12", (channel_id,))
    return [{"title": r[0]} for r in rows if r[0]]


def _recent_cards(channel_id: str, exclude: str | None = None) -> list[dict]:
    rows = db.read("SELECT card FROM channel_opportunities WHERE channel_id = %s "
                   "AND status <> 'replaced' AND (%s::uuid IS NULL OR slate_id <> %s::uuid) "
                   "AND created_at > now() - interval '7 days' ORDER BY created_at DESC LIMIT 18",
                   (channel_id, exclude, exclude))
    out = []
    for (c,) in rows:
        c = json.loads(c) if isinstance(c, str) else (c or {})
        out.append({"title": c.get("working_title"), "concept": {
            "premise": c.get("premise"), "demonstration": c.get("demonstration"),
            "visible_result": c.get("payoff"), "archetype": c.get("archetype")}})
    return out


def _creator(user: dict, channel_id: str) -> dict | None:
    from . import intelligence

    try:
        return intelligence._creator_context(user, channel_id)
    except Exception:  # noqa: BLE001 - the slate still runs without the persona
        return None


def _prior(user: dict, channel_id: str) -> list[dict]:
    from . import intelligence

    try:
        return intelligence._existing_concepts(user, channel_id)
    except Exception:  # noqa: BLE001
        return []


# --- the workflow ---------------------------------------------------------------------

def start_slate(user: dict, channel_id: str, report_id: str | None = None) -> dict:
    """Create a slate from the shared evidence and send its one model call.
    Returns the slate. Database-only in REMOTE_WORKER mode."""
    from . import intelligence

    interests = _interests(channel_id)
    if not interests:
        raise HTTPException(422, "add an interest to this channel first")
    # Interests with stored evidence first (priority order kept), at most
    # MAX_INTERESTS of them: one with nothing to cite would only cost tokens.
    evidence = {i["id"]: _evidence_for(user, i) for i in interests[:10]}
    chosen = [i for i in interests if evidence.get(i["id"])][:MAX_INTERESTS] \
        or interests[:MAX_INTERESTS]
    prior = _prior(user, channel_id)
    pack = build_pack(chosen, evidence, prior, _dismissed(channel_id))
    creator = _creator(user, channel_id)
    niche = (creator or {}).get("niche") or ", ".join(i["label"] for i in interests[:3])
    lines = intelligence.creator_brief(creator, {"name": niche})
    prompt = slate_prompt(pack, lines)
    today = _now().date()
    slate_id = str(uuid.uuid4())
    db.write_one(
        "INSERT INTO opportunity_slates (id, channel_id, user_id, report_id, slate_date, "
        "state, playbook_version, pack, stats, detail) VALUES (%s, %s, %s, %s, %s, 'queued', "
        "%s, %s, %s, %s)",
        (slate_id, channel_id, user["id"], report_id, today, playbook.PLAYBOOK_VERSION,
         json.dumps({**pack, "prompt": prompt}, default=str),
         json.dumps({"prompt_chars": len(prompt), "prompt_tokens_est": len(prompt) // 4,
                     "evidence": len(pack["evidence"])}),
         "Waiting for the computer to propose today's opportunities"))
    if not pack["evidence"]:
        _update_slate(slate_id, state="failed", finished_at=_now(),
                      detail="no stored evidence for any approved interest; research an "
                             "interest first",
                      reason_fewer="; ".join(pack["notes"]) or "no evidence")
        return load_slate(slate_id)
    _send(user, slate_id, KIND_SLATE, prompt, SLATE_SCHEMA)
    return load_slate(slate_id)


def _send(user: dict, slate_id: str | None, kind: str, prompt: str, schema: dict,
          card_id: str | None = None) -> str | None:
    """Enqueue one inference job (REMOTE_WORKER) or run it now (other modes).
    Returns the job id, or None when it ran inline (its result is stored)."""
    from .execution import is_remote

    model = settings.creative_model or settings.script_model or None
    if is_remote():
        from . import remote_inference as ri

        key = ri._key(user["id"], kind, model, SYSTEM, prompt, ri.decode_schema(schema))
        body = {"system": SYSTEM, "prompt": prompt, "schema": ri.decode_schema(schema),
                "kind": kind, "model": ri.worker_model(kind, model) or None,
                "deployment_id": settings.resolved_deployment_id,
                "order_epoch": round(_now().timestamp(), 3),
                "deadline_epoch": round(_now().timestamp() + SLATE_WAIT_SECONDS, 3)}
        with ri._trip() as cur:
            job_id = ri._enqueue(cur, user["id"], ri._capability(kind), key, body)
        if card_id:
            db.write_one("UPDATE channel_opportunities SET angle_job_id = %s, "
                         "status = 'reangling', updated_at = now() WHERE id = %s",
                         (job_id, card_id))
        else:
            _update_slate(slate_id, state="generating", inference_job_id=job_id)
        return job_id
    from . import golden_time
    from .ai import run_ai

    # The same capability-aware policy the topic run uses. Without this the
    # slate ran a model on a machine that had just refused the research call.
    policy = golden_time.inference_policy(kind=kind, model=model)
    if not policy["allowed"]:
        golden_time.note_defer(policy["reason"] or "not admitted")
        detail = f"deferred: {policy['reason']}"
        if card_id:
            _finish_angle(user, card_id, None, detail)
        else:
            _update_slate(slate_id, state="failed", finished_at=_now(),
                          detail=detail, reason_fewer="deferred")
        return None
    result, fallback = run_ai(user, "opportunities", kind, SYSTEM, prompt, schema, model=model)
    output = None if fallback else result
    if card_id:
        _finish_angle(user, card_id, output, None if output else "the model gave no answer")
    else:
        _finish_slate(slate_id, output, None if output else "the model gave no answer")
    return None


def _job_state(job_id: str) -> tuple[str, dict | None, str | None]:
    from . import remote_inference as ri

    with ri._trip() as cur:
        job = ri._fetch(cur, job_id)
    if job is None:
        return "failed", None, "the inference job disappeared"
    if job["state"] == "done":
        try:
            return "done", ri._parse_output((job["result"] or {}).get("output") or ""), None
        except Exception as exc:  # noqa: BLE001
            return "failed", None, str(exc)[:200]
    if job["state"] == "failed":
        return "failed", None, (job.get("error") or "the inference job failed")[:200]
    return job["state"], None, None


def advance(slate: dict) -> dict:
    """Finish a generating slate whose model call has an answer. Database-only;
    safe to call from GET and from the parked pipeline parent."""
    if slate["state"] == "generating" and slate.get("inference_job_id"):
        state, output, error = _job_state(slate["inference_job_id"])
        if state in ("done", "failed"):
            _finish_slate(slate["id"], output, error)
            slate = load_slate(slate["id"]) or slate
    return slate


def _finish_slate(slate_id: str, output: dict | None, error: str | None) -> None:
    slate = load_slate(slate_id)
    if slate is None or slate["state"] in ("done", "failed"):
        return
    if not output or not isinstance(output.get("opportunities"), list):
        _update_slate(slate_id, state="failed", finished_at=_now(),
                      detail=f"the model call failed: {error or 'no opportunities'}")
        return
    user = {"id": slate["user_id"]}
    pack = slate["pack"]
    creator = _creator(user, slate["channel_id"])
    prior = _prior(user, slate["channel_id"]) + _recent_cards(slate["channel_id"], slate_id)
    assessed = assess(output["opportunities"], pack, creator, prior)
    picked, dropped, reason = select(assessed)
    state, detail = slate_outcome(len(picked), len(assessed), reason)
    by_letter = {i["letter"]: i for i in pack["interests"]}
    with db.session() as conn:
        with conn.cursor() as cur:
            for rank, entry in enumerate(picked, 1):
                interest = entry.get("interest") or by_letter.get("a") or {}
                c = card(entry, pack)
                cur.execute(
                    "INSERT INTO channel_opportunities (slate_id, channel_id, interest_id, "
                    "topic_id, rank, archetype, mix, card) VALUES (%s, %s, %s, %s, %s, %s, "
                    "%s, %s)",
                    (slate_id, slate["channel_id"], interest.get("id"),
                     interest.get("topic_id"), rank, entry["archetype"], entry["mix"],
                     json.dumps(c, default=str)))
            cur.execute(
                "UPDATE opportunity_slates SET state = %s, finished_at = now(), "
                "updated_at = now(), reason_fewer = %s, detail = %s, stats = stats || %s "
                "WHERE id = %s",
                (state, reason, detail,
                 json.dumps({"proposed": len(assessed), "picked": len(picked),
                             "dropped": [{"title": d["candidate"].get("title"),
                                          "archetype": d.get("archetype"),
                                          "reason": d["dropped"]} for d in dropped][:12],
                             "mix": sorted({p["mix"] for p in picked})}, default=str),
                 slate_id))


# --- card actions -------------------------------------------------------------------

def _card(channel_id: str, card_id: str) -> dict:
    try:
        card_id = str(uuid.UUID(str(card_id)))
    except (TypeError, ValueError):
        raise HTTPException(404, "opportunity not found")
    rows = db.read(f"SELECT {', '.join(_CARD_COLS)} FROM channel_opportunities "
                   "WHERE id = %s AND channel_id = %s", (card_id, channel_id))
    if not rows:
        raise HTTPException(404, "opportunity not found")
    return _card_row(rows[0])


def set_status(channel_id: str, card_id: str, status: str) -> dict:
    if status not in ("open", "saved", "dismissed"):
        raise HTTPException(422, "unknown status")
    c = _card(channel_id, card_id)
    db.write_one("UPDATE channel_opportunities SET status = %s, updated_at = now() "
                 "WHERE id = %s", (status, c["id"]))
    return _card(channel_id, card_id)


def research(user: dict, channel_id: str, card_ids: list[str]) -> list[dict]:
    """Start one child research run per card. Each run reuses the stored
    evidence of its interest's topic and is steered to develop exactly this
    opportunity (``feedback.opportunity``); runs are independent."""
    from . import channel_research, intelligence

    out = []
    for card_id in list(dict.fromkeys(card_ids))[:CARDS_MAX]:
        c = _card(channel_id, card_id)
        if c["status"] == "researching" and c.get("run_id"):
            out.append({"id": c["id"], "run_id": c["run_id"], "already": True})
            continue
        try:
            interest = channel_research._get(channel_id, c["interest_id"]) if c.get(
                "interest_id") else None
            topic_id = c.get("topic_id") or (channel_research.ensure_topic(
                interest, channel_id, user["id"]) if interest else None)
            if not topic_id:
                raise ValueError("this opportunity has no interest to research")
            body = c["card"]
            feedback = {"more": False, "codes": [], "note": None, "opportunity": {
                "title": body.get("working_title"), "premise": body.get("premise"),
                "archetype": body.get("archetype"), "demonstration": body.get("demonstration"),
                "payoff": body.get("payoff"), "hook": body.get("hook"),
                "card_id": c["id"]}}
            started = intelligence.start_topic_run(topic_id, user, channel_id, "daily",
                                                   force=True,
                                                   interest_id=c.get("interest_id"),
                                                   feedback=feedback)
            db.write_one("UPDATE channel_opportunities SET status = 'researching', run_id = %s, "
                         "updated_at = now() WHERE id = %s", (started.get("run_id"), c["id"]))
            out.append({"id": c["id"], "run_id": started.get("run_id")})
        except (ValueError, HTTPException) as exc:
            out.append({"id": c["id"], "error": getattr(exc, "detail", None) or str(exc)})
    return out


def different_angle(user: dict, channel_id: str, card_id: str) -> dict:
    """One small model call for another angle on the same interest; when it
    lands, the card is replaced by the best new direction."""
    c = _card(channel_id, card_id)
    if c["status"] == "reangling":
        return c
    slate = load_slate(c["slate_id"])
    pack = dict(slate["pack"])
    letter = next((i["letter"] for i in pack["interests"] if i["id"] == c.get("interest_id")), None)
    if letter:
        pack = {**pack, "interests": [i for i in pack["interests"] if i["letter"] == letter],
                "evidence": [e for e in pack["evidence"] if e.get("interest") == letter]}
    siblings = [x["card"].get("working_title") for x in cards_for(c["slate_id"])]
    pack["avoid"] = list(dict.fromkeys([*siblings, *pack.get("avoid", [])]))[:MAX_AVOID]
    prompt = slate_prompt(pack, "", propose=2, focus=c["card"] | {
        "title": c["card"].get("working_title")})
    _send(user, None, KIND_ANGLE, prompt, ANGLE_SCHEMA, card_id=c["id"])
    return _card(channel_id, card_id)


def _finish_angle(user: dict, card_id: str, output: dict | None, error: str | None) -> None:
    rows = db.read(f"SELECT {', '.join(_CARD_COLS)} FROM channel_opportunities WHERE id = %s",
                   (card_id,))
    if not rows:
        return
    c = _card_row(rows[0])
    if c["status"] != "reangling":
        return
    slate = load_slate(c["slate_id"])
    note = None
    picked = []
    if output and isinstance(output.get("opportunities"), list):
        pack = slate["pack"]
        prior = (_prior(user, c["channel_id"]) + _recent_cards(c["channel_id"])
                 + [{"title": c["card"].get("working_title"), "concept": {
                     "premise": c["card"].get("premise"),
                     "demonstration": c["card"].get("demonstration")}}])
        assessed = assess(output["opportunities"], pack, _creator(user, c["channel_id"]), prior)
        picked, _dropped, _ = select(assessed, limit=1, minimum=1)
        if not picked:
            note = "no different angle passed the gates; the card is unchanged"
    else:
        note = f"the model call failed: {error or 'no answer'}"
    if not picked:
        body = {**c["card"], "angle_note": note}
        db.write_one("UPDATE channel_opportunities SET status = 'open', card = %s, "
                     "updated_at = now() WHERE id = %s", (json.dumps(body, default=str), c["id"]))
        return
    entry = picked[0]
    interest = entry.get("interest") or {}
    new_id = str(uuid.uuid4())
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO channel_opportunities (id, slate_id, channel_id, interest_id, "
                "topic_id, rank, archetype, mix, card) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
                (new_id, c["slate_id"], c["channel_id"], interest.get("id") or c["interest_id"],
                 interest.get("topic_id") or c["topic_id"], c["rank"], entry["archetype"],
                 entry["mix"], json.dumps({**card(entry, slate["pack"]),
                                           "replaces": c["card"].get("working_title")},
                                          default=str)))
            cur.execute("UPDATE channel_opportunities SET status = 'replaced', replaced_by = %s, "
                        "updated_at = now() WHERE id = %s", (new_id, c["id"]))


def advance_cards(channel_id: str, cards: list[dict]) -> bool:
    """Finish any "different angle" call that has landed. Returns True when a
    card changed."""
    changed = False
    for c in cards:
        if c["status"] == "reangling" and c.get("angle_job_id"):
            state, output, error = _job_state(c["angle_job_id"])
            if state in ("done", "failed"):
                slate = load_slate(c["slate_id"])
                _finish_angle({"id": slate["user_id"]}, c["id"], output, error)
                changed = True
    return changed


def _run_states(run_ids: list[str]) -> dict:
    if not run_ids:
        return {}
    rows = db.read("SELECT id::text, status, coalesce(ideas_count, 0) FROM research_runs "
                   "WHERE id::text = ANY(%s)", (run_ids,))
    return {r[0]: {"status": r[1], "ideas": int(r[2] or 0)} for r in rows}


def view(channel_id: str) -> dict:
    """What Today shows: the latest slate and its live cards, plus saved ones."""
    slate = latest_slate(channel_id)
    if slate is None:
        return {"slate": None, "cards": [], "saved": [_public(c) for c in saved_cards(channel_id)],
                "playbook_version": playbook.PLAYBOOK_VERSION}
    slate = advance(slate)
    cards = cards_for(slate["id"])
    if advance_cards(channel_id, cards):
        cards = cards_for(slate["id"])
    runs = _run_states([c["run_id"] for c in cards if c.get("run_id")])
    live = [c for c in cards if c["status"] not in ("replaced", "dismissed")]
    public = {k: slate.get(k) for k in ("id", "slate_date", "state", "detail",
                                         "reason_fewer", "playbook_version", "report_id",
                                         "created_at", "finished_at")}
    public["stats"] = {k: v for k, v in (slate.get("stats") or {}).items()
                       if k in ("proposed", "picked", "mix", "dropped", "prompt_tokens_est",
                                "evidence")}
    public["notes"] = (slate.get("pack") or {}).get("notes") or []
    return {"slate": public,
            "cards": [_public(c, runs.get(c.get("run_id") or "")) for c in live],
            "dismissed": len([c for c in cards if c["status"] == "dismissed"]),
            "saved": [_public(c) for c in saved_cards(channel_id)],
            "playbook_version": playbook.PLAYBOOK_VERSION}


def _public(c: dict, run: dict | None = None) -> dict:
    return {"id": c["id"], "rank": c["rank"], "status": c["status"],
            "interest_id": c.get("interest_id"), "run_id": c.get("run_id"),
            "run": run, "created_at": c.get("created_at"), **c["card"]}


# --- API -----------------------------------------------------------------------------

def _own(channel_id: str, user: dict) -> str:
    from . import channel_research

    return channel_research._own(channel_id, user)


def _migrated_or_503(fn):
    try:
        return fn()
    except HTTPException:
        raise
    except Exception as exc:
        if "opportunit" in str(exc) and ("does not exist" in str(exc) or "relation" in str(exc)):
            raise HTTPException(503, "the opportunities migration (0084) is not applied yet")
        raise


@router.get("/me/channels/{channel_id}/opportunities")
def get_opportunities(channel_id: str, request: Request):
    user = current_user(request)
    channel_id = _own(channel_id, user)
    return _migrated_or_503(lambda: view(channel_id))


@router.post("/me/channels/{channel_id}/opportunities/generate")
def generate(channel_id: str, request: Request):
    user = current_user(request)
    channel_id = _own(channel_id, user)
    current = _migrated_or_503(lambda: latest_slate(channel_id))
    if current and current["state"] in ("queued", "generating"):
        return {**view(channel_id), "already_running": True}
    slate = start_slate(user, channel_id)
    audit(user["id"], "channel.opportunities.generate", "creator_channel", channel_id,
          {"slate_id": slate["id"]})
    return view(channel_id)


@router.post("/me/channels/{channel_id}/opportunities/research")
def research_many(channel_id: str, request: Request, payload: dict | None = None):
    """Research selected cards (``{"ids": [...]}``) or every open card
    (``{"all": true}``)."""
    user = current_user(request)
    channel_id = _own(channel_id, user)
    payload = payload or {}
    if payload.get("all"):
        current = latest_slate(channel_id)
        ids = [c["id"] for c in cards_for(current["id"])
               if c["status"] in ("open", "saved")] if current else []
    else:
        ids = [str(i) for i in payload.get("ids") or []]
    if not ids:
        raise HTTPException(422, "choose at least one opportunity")
    started = research(user, channel_id, ids)
    audit(user["id"], "channel.opportunities.research", "creator_channel", channel_id,
          {"cards": len(ids)})
    return {"started": started, **view(channel_id)}


@router.post("/me/channels/{channel_id}/opportunities/{card_id}/research")
def research_one(channel_id: str, card_id: str, request: Request):
    user = current_user(request)
    channel_id = _own(channel_id, user)
    return {"started": research(user, channel_id, [card_id]), **view(channel_id)}


@router.post("/me/channels/{channel_id}/opportunities/{card_id}/angle")
def angle(channel_id: str, card_id: str, request: Request):
    user = current_user(request)
    channel_id = _own(channel_id, user)
    different_angle(user, channel_id, card_id)
    return view(channel_id)


@router.post("/me/channels/{channel_id}/opportunities/{card_id}/dismiss")
def dismiss(channel_id: str, card_id: str, request: Request):
    user = current_user(request)
    channel_id = _own(channel_id, user)
    set_status(channel_id, card_id, "dismissed")
    return view(channel_id)


@router.post("/me/channels/{channel_id}/opportunities/{card_id}/save")
def save(channel_id: str, card_id: str, request: Request, payload: dict | None = None):
    """Save for later; ``{"saved": false}`` puts it back."""
    user = current_user(request)
    channel_id = _own(channel_id, user)
    keep = (payload or {}).get("saved", True)
    set_status(channel_id, card_id, "saved" if keep else "open")
    return view(channel_id)


@router.get("/me/playbook")
def get_playbook(request: Request):
    current_user(request)
    return playbook.as_dict()
