"""The daily research brain.

For each enabled game it pulls three free, official sources (YouTube Data API,
Reddit, gaming-news RSS), passes the raw signal to the one AI client, and stores
the result as sourced mission candidates. An idea is only stored when it cites a
real source from the feed; an idea with no source is never shown.

Source fetching and idea writing are separate facts. Live sources are fetched
whenever a source key exists — independently of the AI provider — so a stored
YouTube key is actually read. The saved sample feed is used only when no source
key exists or every live fetch fails, and that is flagged per run as
`source_fallback`. A recorded/stub AI provider flags `ai_fallback`; the two are
reported separately so a live YouTube run is never mistaken for a full live run.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import os
import pathlib
import re
import threading
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zoneinfo

import jsonschema

from editorial import score_card as editorial_score

from . import db
from .ai import run_ai
from .config import settings
from .keys import resolve
from .users import audit

CONTRACTS = pathlib.Path(__file__).resolve().parents[1] / "contracts"
if not CONTRACTS.exists():
    CONTRACTS = pathlib.Path(__file__).resolve().parents[2] / "contracts"
CARD_SCHEMA = json.loads((CONTRACTS / "mission-card.schema.json").read_text())
SAMPLE_FEED = pathlib.Path(__file__).resolve().parent / "research_sample.json"

NEWS_FEEDS = [
    "https://www.polygon.com/rss/index.xml",
    "https://kotaku.com/rss",
    "https://www.rockpapershotgun.com/feed",
    "https://www.eurogamer.net/feed",
]

SYSTEM = (
    "You write playable missions for a gameplay Shorts platform. You are given "
    "real, current sources about the game. Write ideas that answer what players "
    "are talking about right now. Every idea must cite at least one source URL "
    "from the list, using the exact URL. Never invent a source. Never use story "
    "spoilers, online cheats, or trademarked names in a title. Return JSON only."
)


# --- HTTP helpers ---------------------------------------------------------

def _get(url: str, headers: dict | None = None, timeout: int = 10):
    req = urllib.request.Request(url, headers=headers or {"User-Agent": settings.reddit_user_agent})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def _get_json(url: str, headers: dict | None = None) -> dict | None:
    try:
        return json.loads(_get(url, headers))
    except Exception:
        return None


def _get_text(url: str, headers: dict | None = None) -> str | None:
    try:
        return _get(url, headers).decode("utf-8", "replace")
    except Exception:
        return None


# --- Sources --------------------------------------------------------------

def _youtube_sources(game: dict) -> list[dict]:
    api_key = resolve("youtube")
    if not api_key:
        return []
    query = urllib.parse.quote(f"{game['name']} gameplay")
    url = (
        "https://www.googleapis.com/youtube/v3/search?part=snippet"
        f"&q={query}&order=viewCount&type=video&maxResults=10"
        f"&key={api_key}"
    )
    data = _get_json(url)
    out = []
    for item in (data or {}).get("items", []):
        video_id = (item.get("id") or {}).get("videoId")
        snippet = item.get("snippet") or {}
        if not video_id or not snippet.get("title"):
            continue
        out.append({
            "kind": "youtube",
            "title": snippet["title"],
            "url": f"https://www.youtube.com/watch?v={video_id}",
            "external_id": video_id,
            "published_at": snippet.get("publishedAt"),
        })
    return out


def _reddit_headers() -> dict:
    """OAuth when a read-only app is configured, else the public JSON UA."""
    client_id = resolve("reddit_client")
    client_secret = resolve("reddit_secret")
    if not (client_id and client_secret):
        return {"User-Agent": settings.reddit_user_agent}
    try:
        import base64

        token = _post_form(
            "https://www.reddit.com/api/v1/access_token",
            {"grant_type": "client_credentials"},
            headers={
                "User-Agent": settings.reddit_user_agent,
                "Authorization": "Basic "
                + base64.b64encode(
                    f"{client_id}:{client_secret}".encode()
                ).decode(),
            },
        )
        access = (token or {}).get("access_token")
        if access:
            return {"User-Agent": settings.reddit_user_agent, "Authorization": f"Bearer {access}"}
    except Exception:
        pass
    return {"User-Agent": settings.reddit_user_agent}


def _post_form(url: str, form: dict, headers: dict | None = None) -> dict | None:
    try:
        data = urllib.parse.urlencode(form).encode()
        req = urllib.request.Request(url, data=data, headers=headers or {})
        with urllib.request.urlopen(req, timeout=10) as resp:
            return json.load(resp)
    except Exception:
        return None


def _reddit_sources(game: dict) -> list[dict]:
    sub = re.sub(r"[^a-zA-Z0-9]", "", game["slug"]) or "gaming"
    headers = _reddit_headers()
    data = _get_json(f"https://www.reddit.com/r/{sub}/hot.json?limit=10", headers)
    if not data:
        query = urllib.parse.quote(game["name"])
        data = _get_json(f"https://www.reddit.com/search.json?q={query}&sort=hot&limit=10", headers)
    out = []
    for child in (data or {}).get("data", {}).get("children", []):
        post = child.get("data") or {}
        permalink = post.get("permalink")
        title = post.get("title")
        if not permalink or not title:
            continue
        out.append({
            "kind": "reddit",
            "title": title,
            "url": f"https://www.reddit.com{permalink}",
            "external_id": post.get("id"),
            "published_at": (
                datetime.datetime.fromtimestamp(
                    post["created_utc"], datetime.timezone.utc
                ).isoformat()
                if post.get("created_utc") else None
            ),
        })
    return out


def _news_sources(game: dict) -> list[dict]:
    name = game["name"].lower()
    out = []
    for feed in NEWS_FEEDS:
        text = _get_text(feed)
        if not text:
            continue
        try:
            root = ET.fromstring(text)
        except ET.ParseError:
            continue
        for item in root.iter():
            if not item.tag.lower().endswith("item"):
                continue
            title = next((c.text for c in item if c.tag.lower().endswith("title")), "") or ""
            link = next((c.text for c in item if c.tag.lower().endswith("link")), "") or ""
            desc = next((c.text for c in item if c.tag.lower().endswith("description")), "") or ""
            if name in title.lower() or name in desc.lower():
                out.append({
                    "kind": "news",
                    "title": title.strip()[:200],
                    "url": link.strip(),
                    "external_id": None,
                    "published_at": None,
                })
            if len(out) >= 10:
                return out
    return out


def sample_feed() -> list[dict]:
    data = json.loads(SAMPLE_FEED.read_text())
    return data.get("sources", [])


def _sample_fallback() -> list[dict]:
    """The saved sample feed, only for an explicit test/dev run.

    A production or distributed request with no source key gets an empty feed
    and an honest ``source_fallback`` flag, never a synthetic YouTube/Reddit
    list. ``sample_feed`` itself stays a pure reader so tests can assert on the
    fixture; this is the gate every production caller goes through.
    """
    if not getattr(settings, "allow_sample_fixtures", False):
        return []
    return sample_feed()


def gather_sources(game: dict) -> tuple[list[dict], bool]:
    """Return (sources, used_sample_fallback). Never raises.

    A configured source key is always used; the sample feed is a fallback of
    last resort, not the default. News has no key, so it is tried whenever any
    keyed source is configured (it is independent and free).
    """
    keyed = {
        "youtube": bool(resolve("youtube")),
        "reddit": bool(resolve("reddit_client") and resolve("reddit_secret")),
    }
    if not any(keyed.values()):
        return _sample_fallback(), True

    sources: list[dict] = []
    for name, fetch in (
        ("youtube", _youtube_sources),
        ("reddit", _reddit_sources),
        ("news", _news_sources),
    ):
        if name in keyed and not keyed[name]:
            continue
        try:
            got = fetch(game)
        except Exception:
            continue
        sources.extend(got or [])
    # Deduplicate by URL, keeping the first (most specific) source.
    seen = set()
    unique = []
    for source in sources:
        url = source.get("url")
        if not url or url in seen:
            continue
        seen.add(url)
        unique.append(source)
    if not unique:
        return _sample_fallback(), True
    return unique, False


# --- Idea generation ------------------------------------------------------

def generate_ideas(game: dict, sources: list[dict]) -> tuple[list[dict], bool]:
    """Return (ideas, fallback). Each idea carries only verified source URLs.

    Sources are cited by short id (`s1`, `s2`, …), not by long URL: models copy
    short ids reliably and mangle long URLs, and an id that is not in the feed
    is dropped.
    """
    if not sources:
        return [], False
    labelled = [{**s, "id": f"s{i + 1}"} for i, s in enumerate(sources)]
    prompt = (
        f"Game: {game['name']}\n\nSources (cite their id exactly, e.g. s1):\n"
        + json.dumps(
            [
                {"id": s["id"], "kind": s["kind"], "title": s["title"], "url": s["url"]}
                for s in labelled
            ],
            ensure_ascii=False,
        )
    )
    result, fallback = run_ai({"id": None}, "research", "research", SYSTEM, prompt)
    if fallback or not result:
        return [], True

    known = {s["id"]: s for s in labelled}
    ideas = []
    for raw in (result or {}).get("ideas", []):
        raw = dict(raw)
        cited_ids = [i for i in raw.pop("source_ids", []) if i in known]
        if not cited_ids:
            continue  # accuracy: an idea with no real source is not shown
        cited = [known[i]["url"] for i in cited_ids]
        card = {
            "question": raw.get("question", ""),
            "hook_text": raw.get("hook_text", ""),
            "setup": raw.get("setup", ""),
            "win_condition": raw.get("win_condition", ""),
            "result_type": raw.get("result_type", ""),
            "est_minutes": raw.get("est_minutes", 8),
            "title_options": raw.get("title_options", []),
            "mode": raw.get("mode", "free_roam"),
        }
        try:
            jsonschema.validate(card, {**CARD_SCHEMA, "required": [
                k for k in CARD_SCHEMA["required"]
                if k not in ("id", "status", "evidence", "policy")
            ]})
        except jsonschema.ValidationError:
            continue
        ideas.append({"card": card, "source_urls": cited})
    # No surviving idea is a failure to synthesize, reported as such.
    return ideas, not ideas


def _new_id(game_id: str, question: str, salt: int = 0) -> str:
    digest = hashlib.sha256(f"{game_id}:{question}:{salt}".encode()).hexdigest()
    return f"m_{int(digest, 16) % 100_000_000:08d}"


def store_ideas(game_id: str, ideas: list[dict], sources: list[dict]) -> int:
    known = {s["url"]: s for s in sources}
    stored = 0
    with db.session() as conn:
        with conn.cursor() as cur:
            for idea in ideas:
                card = dict(idea["card"])
                for salt in range(1000):
                    card["id"] = _new_id(game_id, card["question"], salt)
                    cur.execute("SELECT 1 FROM missions WHERE id = %s", (card["id"],))
                    if cur.fetchone() is None:
                        break
                card["status"] = "unverified"
                card["evidence"] = {
                    "askers": 0,
                    "source_video_ids": [known[u].get("external_id") for u in idea["source_urls"] if known[u].get("external_id")],
                }
                card["policy"] = {"spoiler": False, "online_exploit": False}
                # The engine scores the evidence it has; unevidenced dimensions
                # stay at zero rather than being guessed.
                card["editorial"] = editorial_score(
                    card, [known[u] for u in idea["source_urls"]]
                )
                jsonschema.validate(card, CARD_SCHEMA)
                cur.execute(
                    "INSERT INTO missions (id, card, status, game_id) "
                    "VALUES (%s, %s, 'candidate', %s) "
                    "ON CONFLICT (id) DO UPDATE SET card = EXCLUDED.card, game_id = EXCLUDED.game_id",
                    (card["id"], json.dumps(card), game_id),
                )
                for url in idea["source_urls"]:
                    source = known[url]
                    cur.execute(
                        "INSERT INTO mission_sources (mission_id, kind, title, url, external_id, published_at) "
                        "VALUES (%s, %s, %s, %s, %s, %s) "
                        "ON CONFLICT DO NOTHING",
                        (
                            card["id"], source["kind"], source["title"], source["url"],
                            source.get("external_id"), source.get("published_at"),
                        ),
                    )
                stored += 1
    return stored


# --- Runs -----------------------------------------------------------------

RESEARCH_STAGES = ("fetch", "write", "store")


def _game_by_id(game_id: str) -> dict:
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, slug, name, genre, release_date, art_url FROM games WHERE id = %s",
                (game_id,),
            )
            row = cur.fetchone()
    if row is None:
        raise ValueError("game not found")
    return {
        "id": str(row[0]), "slug": row[1], "name": row[2],
        "genre": row[3],
        "release_date": row[4].isoformat() if row[4] else None,
        "art_url": row[5],
    }


def _start_run(game_id: str) -> str:
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO research_runs (game_id, status, stage, detail) "
                "VALUES (%s, 'running', 'queued', 'Waiting for a worker…') RETURNING id",
                (game_id,),
            )
            return str(cur.fetchone()[0])


def _set_stage(run_id: str, stage: str, detail: str) -> None:
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE research_runs SET stage = %s, detail = %s WHERE id = %s",
                (stage, detail, run_id),
            )


def execute_research(run_id: str, game_id: str, actor_id: str | None) -> dict:
    """The pipeline, writing its stage as it moves. Raises on failure."""
    game = _game_by_id(game_id)
    started = time.monotonic()
    counts: dict[str, int] = {}
    source_fallback = False
    ai_fallback = False
    provider = (settings.llm_provider or "").lower()
    try:
        _set_stage(run_id, "fetch", "Fetching live YouTube, Reddit and gaming news…")
        sources, source_fallback = gather_sources(game)
        for source in sources:
            counts[source["kind"]] = counts.get(source["kind"], 0) + 1
        kinds = ", ".join(sorted(counts)) or "no"
        origin = "sample feed" if source_fallback else f"live sources ({kinds})"
        sample_output = provider in ("recorded", "stub")
        _set_stage(
            run_id, "write",
            f"{len(sources)} {origin} fetched — "
            + (
                "the AI is writing ideas…"
                if not sample_output
                else f"AI provider is '{provider}' (labelled sample output) — writing ideas…"
            ),
        )
        # A recorded/stub provider is an explicitly labelled stand-in, not a
        # failure: it may still write ideas from real fetched sources, and the
        # run is flagged as sample output so it is never mistaken for live AI.
        ideas, ai_fallback = generate_ideas(game, sources)
        _set_stage(run_id, "store", f"Storing {len(ideas)} sourced idea(s)…")
        stored = store_ideas(game_id, ideas, sources) if ideas else 0
        result = {
            "run_id": run_id,
            "game_id": game_id,
            "sources": counts,
            "ideas": stored,
            "source_fallback": source_fallback,
            "ai_fallback": ai_fallback,
            "ai_sample": sample_output,
            "fallback": source_fallback or ai_fallback or sample_output,
            "provider": provider,
            "latency_ms": int((time.monotonic() - started) * 1000),
        }
        _finish_run(
            run_id, "done", counts, stored,
            source_fallback, ai_fallback, result["fallback"], None,
        )
        # `fallback` carries the sample-provider flag; ai_fallback stays strict.
        audit(actor_id, "research.run", "game", game_id, result)
        return result
    except Exception as exc:
        _finish_run(run_id, "failed", counts, 0, source_fallback, ai_fallback, True, str(exc))
        raise


def run_research(game_id: str, actor_id: str | None = None) -> dict:
    """Synchronous run, used by the daily loop."""
    _game_by_id(game_id)
    return execute_research(_start_run(game_id), game_id, actor_id)


def start_research(game_id: str, actor_id: str | None = None) -> dict:
    """Start a run in the background and return at once, so the admin can watch
    it move through fetch → write → store instead of waiting on a blocking call."""
    _game_by_id(game_id)
    run_id = _start_run(game_id)
    threading.Thread(
        target=execute_research,
        args=(run_id, game_id, actor_id),
        name=f"research-{run_id}",
        daemon=True,
    ).start()
    return {"run_id": run_id, "status": "running", "stage": "queued"}


RUN_COLUMNS = (
    "r.id, r.game_id, g.name, r.status, r.stage, r.detail, "
    "r.source_counts, r.ideas_count, r.fallback, r.source_fallback, "
    "r.ai_fallback, r.error, r.created_at, r.finished_at"
)


def _serialize_run(r) -> dict:
    return {
        "id": str(r[0]),
        "game_id": str(r[1]),
        "game_name": r[2],
        "status": r[3],
        "stage": r[4],
        "detail": r[5],
        "source_counts": r[6],
        "ideas_count": r[7],
        "fallback": r[8],
        "source_fallback": r[9],
        "ai_fallback": r[10],
        "error": r[11],
        "created_at": r[12].isoformat() if r[12] else None,
        "finished_at": r[13].isoformat() if r[13] else None,
    }


def get_run(run_id: str) -> dict | None:
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                f"SELECT {RUN_COLUMNS} FROM research_runs r "
                "JOIN games g ON g.id = r.game_id WHERE r.id = %s",
                (run_id,),
            )
            row = cur.fetchone()
    return _serialize_run(row) if row else None


def recent_runs(limit: int = 10) -> list[dict]:
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                f"SELECT {RUN_COLUMNS} FROM research_runs r "
                "JOIN games g ON g.id = r.game_id "
                "ORDER BY r.created_at DESC LIMIT %s",
                (limit,),
            )
            rows = cur.fetchall()
    return [_serialize_run(r) for r in rows]


def _finish_run(
    run_id: str,
    status: str,
    counts: dict,
    ideas: int,
    source_fallback: bool,
    ai_fallback: bool,
    fallback: bool,
    error: str | None,
):
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE research_runs SET status = %s, source_counts = %s, ideas_count = %s, "
                "fallback = %s, source_fallback = %s, ai_fallback = %s, "
                "error = %s, finished_at = now() WHERE id = %s",
                (
                    status, json.dumps(counts), ideas, fallback,
                    source_fallback, ai_fallback, error, run_id,
                ),
            )


def _now() -> datetime.datetime:
    try:
        return datetime.datetime.now(zoneinfo.ZoneInfo(settings.research_timezone))
    except Exception:
        return datetime.datetime.now(datetime.timezone.utc)


def _past_scheduled_hour() -> bool:
    return _now().hour >= settings.research_hour


def daily_research() -> list[str]:
    """Run today's research for every enabled game that has not run yet.

    Idempotent: the date gate is a database read, so a second API replica (or a
    restart) does not produce a second run. Returns the game ids that ran.
    """
    ran = []
    if not _past_scheduled_hour():
        return ran
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id FROM games WHERE enabled = true ORDER BY created_at")
            game_ids = [str(r[0]) for r in cur.fetchall()]
    today = _now().date().isoformat()
    for game_id in game_ids:
        try:
            with db.session() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        "SELECT 1 FROM research_runs WHERE game_id = %s AND created_at::date = %s LIMIT 1",
                        (game_id, today),
                    )
                    if cur.fetchone() is not None:
                        continue
            run_research(game_id)
            ran.append(game_id)
        except Exception:
            continue
    return ran


def _source(r) -> dict:
    return {
        "kind": r[0],
        "title": r[1],
        "url": r[2],
        "external_id": r[3],
        "published_at": r[4].isoformat() if r[4] else None,
    }


def sources_map(cur, mission_ids: list[str]) -> dict[str, list[dict]]:
    """All sources for a page of missions in one query (a per-row query would
    cost one Neon round trip each)."""
    if not mission_ids:
        return {}
    cur.execute(
        "SELECT mission_id, kind, title, url, external_id, published_at FROM mission_sources "
        "WHERE mission_id = ANY(%s) ORDER BY mission_id, created_at",
        (mission_ids,),
    )
    out: dict[str, list[dict]] = {}
    for r in cur.fetchall():
        out.setdefault(r[0], []).append(_source(r[1:]))
    return out


def card_with_sources(cur, mission_id: str) -> dict:
    """A mission plus its real sources. Used by the dare editor."""
    cur.execute("SELECT id, card, status, score FROM missions WHERE id = %s", (mission_id,))
    row = cur.fetchone()
    if row is None:
        return {}
    return {
        "id": row[0],
        "card": row[1],
        "status": row[2],
        "score": row[3],
        "sources": sources_map(cur, [mission_id]).get(mission_id, []),
    }


def recover_interrupted() -> int:
    """Mark runs still `running` at boot as failed. An interrupted run is not a
    completed one; the owner can retry it deliberately."""
    with db.session() as conn:
        with conn.cursor() as cur:
            # Only the legacy game runs. Topic runs are owned by
            # intelligence.recover_interrupted, which checks the job lease; a
            # blanket update here would mark a live topic brief as failed.
            cur.execute(
                "UPDATE research_runs SET status = 'failed', "
                "error = 'interrupted before completion', finished_at = now() "
                "WHERE status = 'running' AND topic_id IS NULL AND game_id IS NOT NULL"
            )
            return cur.rowcount


def start_scheduler(autonomous: bool = True) -> None:
    """Start the DB-gated loops. No extra dependency; the date gate makes it
    safe to run in every API replica.

    ``autonomous`` is the only switch: turning it off stops the daily mission
    scheduler (``loop``) but never the minute ``sweeper``. Stale-lease reaping,
    checkpoint recovery, device-stop resume, job reconciliation and interrupted
    package recovery are maintenance a creator's own requests depend on, so
    disabling autonomous research must not silence them.
    """
    import threading

    def sweep():
        # Cheap, idempotent state repairs: every minute, so a stuck run is
        # reported within a minute instead of after the next 5-minute tick.
        for name in ("expire_stale_waiting", "reconcile_orphaned_waiting",
                     "reap_stale_device_leases",
                     "auto_resume_device_stops", "prioritize_high_value_work"):
            try:
                from . import intelligence

                getattr(intelligence, name)()
            except Exception:
                pass
        try:
            from .ideas import fail_stranded_scripts, reconcile_stranded_scripts

            fail_stranded_scripts()
            # Re-queue a durable write for a script whose job is gone, so a
            # script survives an API restart or a worker disconnect on its own.
            reconcile_stranded_scripts()
        except Exception:
            pass
        # Every stored idea carries a real editorial verdict. Recovery used to
        # save `editorial = {}`, which read as "unrated" and could never be
        # recommended; the canonical assessment is deterministic, so the sweep
        # fills any still missing (bounded, idempotent, no model call).
        try:
            from .candidate_recovery import reassess_ideas

            reassess_ideas(limit=10)
        except Exception:
            pass
        try:
            from .worker_protocol import expire_overdue_jobs

            expire_overdue_jobs()
        except Exception:
            pass
        try:
            from .script_studio import fail_stranded_studio

            fail_stranded_studio()
        except Exception:
            pass
        # Knowledge upkeep (Golden Time): refetch extracted pages whose
        # freshness window has passed. Retrieval-only and cheap, run at most
        # once a day, and only when the operating mode admits maintenance —
        # never ahead of a creator's own request.
        try:
            from . import golden_time, knowledge
            from .settings_store import get as stored, set as store
            from .research_worker import PRIORITY_BACKGROUND

            today = datetime.date.today().isoformat()
            if (stored("knowledge_refresh_day") != today
                    and golden_time.admit(
                        "knowledge.refresh",
                        {"priority": PRIORITY_BACKGROUND})[0]):
                knowledge.refresh(limit=8)
                store("knowledge_refresh_day", today)
        except Exception:  # noqa: BLE001 - upkeep must never break the sweep
            pass
        # Daily channel pipelines: the hard deadline holds even while the
        # research queue is busy, and a pipeline whose job died is closed.
        try:
            from . import daily_pipeline

            daily_pipeline.enforce_deadlines()
            daily_pipeline.reconcile()
        except Exception:
            pass

    def sweeper():
        while True:
            sweep()
            time.sleep(60)

    threading.Thread(target=sweeper, name="research-sweeper", daemon=True).start()

    def loop():
        # One scheduler per deployment. A second API process on the same
        # database (a stale worktree, a second dev stack) must not enqueue its
        # own copy of the daily work. The lease is DB-backed, so a replica that
        # dies without releasing is replaced once its lease expires.
        from . import scheduler_lease

        identity = scheduler_lease.process_identity()
        while True:
            if not scheduler_lease.guard(identity):
                time.sleep(30)
                continue
            # The game-based daily trigger is retired from the creator product.
            # It stays available behind an explicit opt-in; gaming channels
            # research through channel interests like every other niche.
            if os.environ.get("LEGACY_GAME_RESEARCH", "").lower() in ("1", "true"):
                try:
                    daily_research()
                except Exception:
                    pass
            # Everything this scheduler starts is background work: it claims
            # after research a creator is waiting for (research_worker.background).
            # Golden Time decides whether this machine should do it at all:
            # a mode that does not admit the class, or resources that cannot
            # carry a model call, skips the tick instead of queueing work the
            # computer cannot afford.
            from .research_worker import PRIORITY_BACKGROUND, background
            from . import golden_time

            def admitted(kind: str) -> bool:
                ok, _ = golden_time.admit(kind, {"priority": PRIORITY_BACKGROUND})
                return ok

            def admitted_light(kind: str) -> bool:
                # Scheduled daily discovery is retrieval-first: it must run on
                # battery or low memory so the feed never starves. The heavy
                # model calls inside it are deferred by the normal gate.
                ok, _ = golden_time.admit(
                    kind, {"priority": PRIORITY_BACKGROUND}, lightweight=True)
                return ok

            try:
                from .intelligence import daily_topic_research

                if admitted("research_topic.v2"):
                    with background():
                        daily_topic_research()
            except Exception:
                pass
            # Opt-in, per-channel trend radar: the same loop, a second gated
            # call, never a second scheduler. Each channel's own interval is
            # enforced inside `scan_due_channels` itself (a DB read), so this
            # outer 300s tick is just how often it gets a chance to check.
            try:
                from . import trend_radar

                if admitted("channel_audit.v2"):
                    with background():
                        trend_radar.scan_due_channels()
            except Exception:
                pass
            # Opt-in daily intelligence pipeline per channel: one bounded
            # parent job per channel per local day, queued here, run by the
            # research queue. Its own date gate is a unique index.
            try:
                from . import daily_pipeline

                if admitted_light("channel_daily.v2"):
                    with background():
                        daily_pipeline.scan_due()
            except Exception:
                pass
            # Renew while waiting. The lease lasts 120 s and the tick is 300 s,
            # so renewing only once per tick left it free three minutes in five:
            # a second API process could take it in between, and /healthz/runtime
            # reported a live scheduler as holding nothing.
            for _ in range(5):
                time.sleep(60)
                scheduler_lease.guard(identity)

    if autonomous:
        threading.Thread(target=loop, name="research-scheduler", daemon=True).start()
