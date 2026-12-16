"""Integration key management.

Keys are encrypted at rest and never returned in full. The admin can paste a
key, test it against the real provider, and see the last result. Research and
the AI client read `resolve()` first and fall back to the environment only when
no stored key exists.
"""
from __future__ import annotations

import base64
import json
import urllib.error
import urllib.parse
import urllib.request

from fastapi import APIRouter, Depends, HTTPException, Request

from key_crypto import decrypt, encrypt, mask

from . import db
from .config import settings
from .settings_store import get as stored
from .users import audit, current_user, require_admin

router = APIRouter(dependencies=[Depends(require_admin)])

# name -> (label, environment fallback, docs, group)
INTEGRATIONS: dict[str, dict[str, str]] = {
    "youtube": {
        "label": "YouTube Data API",
        "env": "youtube_api_key",
        "docs": "https://console.cloud.google.com/apis/credentials",
        "group": "Research sources",
    },
    "reddit_client": {
        "label": "Reddit client ID",
        "env": "reddit_client_id",
        "docs": "https://www.reddit.com/prefs/apps",
        "group": "Research sources",
    },
    "reddit_secret": {
        "label": "Reddit client secret",
        "env": "reddit_client_secret",
        "docs": "https://www.reddit.com/prefs/apps",
        "group": "Research sources",
    },
    "rawg": {
        "label": "RAWG game database",
        "env": "rawg_api_key",
        "docs": "https://rawg.io/apidocs",
        "group": "Research sources",
    },
    "brave": {
        "label": "Brave Search (web search + Quora indexed discovery)",
        "env": "brave_api_key",
        "docs": "https://api-dashboard.search.brave.com/documentation",
        "group": "Research sources",
    },
    "socialcrawl": {
        "label": "SocialCrawl (primary social + web research)",
        "env": "socialcrawl_api_key",
        "docs": "https://www.socialcrawl.dev/dashboard/api",
        "group": "Research sources",
    },
    "tavily": {
        "label": "Tavily (recent web search)",
        "env": "tavily_api_key",
        "docs": "https://app.tavily.com/home",
        "group": "Research sources",
    },
    "exa": {
        "label": "Exa (semantic web discovery)",
        "env": "exa_api_key",
        "docs": "https://dashboard.exa.ai/api-keys",
        "group": "Research sources",
    },
    "firecrawl": {
        "label": "Firecrawl (selective page extraction)",
        "env": "firecrawl_api_key",
        "docs": "https://www.firecrawl.dev/app/api-keys",
        "group": "Research sources",
    },
    "llm": {
        "label": "AI provider key",
        "env": "llm_api_key",
        "docs": "https://opencode.ai/zen",
        "group": "AI",
    },
    "longcat": {
        "label": "LongCat (LongCat-2.5)",
        "env": "longcat_api_key",
        "docs": "https://longcat.chat/platform/docs/api/chat",
        "group": "AI",
    },
}

RESEARCH_KEYS = ("youtube", "reddit_client", "reddit_secret", "brave", "socialcrawl",
                 "tavily", "exa", "firecrawl")


# --- storage ---------------------------------------------------------------

def _row(name: str):
    try:
        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT value_encrypted, status, status_detail, tested_at "
                    "FROM integration_keys WHERE name = %s",
                    (name,),
                )
                return cur.fetchone()
    except Exception:
        # A missing table (pre-migration) or a dropped connection reads as no
        # stored key; the environment fallback still works.
        return None


def _write_status(name: str, status: str, detail: str | None) -> None:
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO integration_keys "
                "(name, value_encrypted, status, status_detail, tested_at, updated_at) "
                "VALUES (%s, NULL, %s, %s, now(), now()) "
                "ON CONFLICT (name) DO UPDATE SET "
                "status = EXCLUDED.status, status_detail = EXCLUDED.status_detail, "
                "tested_at = EXCLUDED.tested_at, updated_at = now()",
                (name, status, detail),
            )


def resolve(name: str) -> str:
    """Stored key first, environment second. Never raises.

    In strict keyless mode (``CLIPDESK_KEYLESS=1``) nothing resolves: a
    credential inherited from the process environment, from a dotenv file or
    from the database cannot leak into a run that is supposed to be
    credential-free. That is the point of the mode — the caller must be able to
    prove the absence, not assume it.
    """
    spec = INTEGRATIONS.get(name)
    if spec is None:
        return ""
    if getattr(settings, "keyless_mode", False):
        return ""
    row = _row(name)
    if row and row[0]:
        value = decrypt(settings.session_secret, row[0])
        if value:
            return value
    return getattr(settings, spec["env"], "") or ""


def research_sources_configured() -> bool:
    return bool(
        resolve("youtube")
        or resolve("socialcrawl")
        or (resolve("reddit_client") and resolve("reddit_secret"))
    )


def resolve_many(names: tuple[str, ...]) -> dict[str, str]:
    """``resolve()`` for several integrations in the one round trip ``_rows()``
    already makes, instead of one query per name. Use this wherever more
    than one credential's presence is checked in the same call (e.g. a
    research run's source plan) — not ``resolve()`` in a loop."""
    rows = _rows()
    out: dict[str, str] = {}
    for name in names:
        spec = INTEGRATIONS.get(name)
        if spec is None:
            out[name] = ""
            continue
        if getattr(settings, "keyless_mode", False):
            out[name] = ""
            continue
        row = rows.get(name)
        value = decrypt(settings.session_secret, row[1]) if row and row[1] else ""
        out[name] = value or (getattr(settings, spec["env"], "") or "")
    return out


def configured_many(names: tuple[str, ...]) -> dict[str, bool]:
    """Presence check that reads the environment FIRST.

    A stored key still wins for the actual value in ``resolve`` /
    ``resolve_many``, but a provider whose key is already in the environment is
    configured without a database round trip. This matters because the stored
    keys live in Postgres: on a managed database one read is ~1-3 s, and the
    planning stage's short timeout used to read that as "no key", silently
    dropping Exa/Firecrawl/SocialCrawl from every run.
    """
    out: dict[str, bool] = {}
    missing: list[str] = []
    keyless = getattr(settings, "keyless_mode", False)
    for name in names:
        spec = INTEGRATIONS.get(name)
        env_value = ((getattr(settings, spec["env"], "") or "")
                     if spec and not keyless else "")
        if env_value:
            out[name] = True
        else:
            out[name] = False
            missing.append(name)
    if missing and not keyless:
        rows = _rows()
        for name in missing:
            row = rows.get(name)
            out[name] = bool(row and row[1])
    return out


def _rows() -> dict:
    """Every stored key in one round trip; the admin overview polls this."""
    try:
        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT name, value_encrypted, status, status_detail, tested_at "
                    "FROM integration_keys WHERE name = ANY(%s)",
                    (list(INTEGRATIONS),),
                )
                return {r[0]: r for r in cur.fetchall()}
    except Exception:
        return {}


def status_list() -> dict:
    rows = _rows()
    integrations = []
    for name, spec in INTEGRATIONS.items():
        row = rows.get(name)
        env_value = getattr(settings, spec["env"], "") or ""
        stored_value = bool(row and row[1])
        value = decrypt(settings.session_secret, row[1]) if stored_value else env_value
        integrations.append({
            "name": name,
            "label": spec["label"],
            "group": spec["group"],
            "docs": spec["docs"],
            "env_var": spec["env"],
            "masked": mask(value),
            "configured": bool(value),
            "source": "stored" if stored_value else ("env" if env_value else "none"),
            "status": (row[2] if row else None) or "untested",
            "status_detail": row[3] if row else None,
            "tested_at": row[4].isoformat() if row and row[4] else None,
        })
    by_name = {i["name"]: i for i in integrations}
    configured = bool(
        by_name.get("youtube", {}).get("configured")
        or (by_name.get("reddit_client", {}).get("configured")
            and by_name.get("reddit_secret", {}).get("configured"))
    )
    return {
        "integrations": integrations,
        "research_sources_configured": configured,
    }


# --- tests -----------------------------------------------------------------

def _status_from_http(url: str, headers: dict | None = None):
    try:
        req = urllib.request.Request(url, headers=headers or {})
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status, ""
    except urllib.error.HTTPError as exc:
        return exc.code, ""
    except Exception as exc:  #URLError, timeout, TLS
        return None, type(exc).__name__


def _test_youtube(key: str) -> tuple[str, str]:
    """videos.list on one public id: 1 quota unit (search.list would cost 100).
    A quota refusal is reported as such, not as a bad key."""
    from . import connectors

    if not key:
        return "untested", "No YouTube Data API key saved."
    url = "https://www.googleapis.com/youtube/v3/videos?" + urllib.parse.urlencode({
        "part": "id", "id": "dQw4w9WgXcQ", "key": key,
    })
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "clipdesk-research/0.2"})
        with urllib.request.urlopen(req, timeout=10) as resp:
            code = resp.status
    except urllib.error.HTTPError as exc:
        body = exc.read(4000) if exc.fp else b""
        kind, reason = connectors.classify_http("youtube", exc.code, body)
        connectors._status("youtube", False, f"http {exc.code}", http_status=exc.code,
                           kind=kind, reason=reason)
        if kind == "quota_exhausted":
            connectors.mark_youtube_quota_exhausted(exc.code, reason, key=key)
            return "connected", "Key accepted, but " + reason[0].lower() + reason[1:]
        if kind == "rate_limited":
            return "connected", "Key accepted; " + reason[0].lower() + reason[1:]
        if kind == "key_rejected":
            return "invalid", reason
        return "unreachable", reason
    except Exception as exc:  # noqa: BLE001 - URLError, timeout, TLS
        return "unreachable", f"Could not reach YouTube ({type(exc).__name__})."
    if code == 200:
        connectors._status("youtube", True, "key test passed (1 unit)")
        return "connected", "YouTube Data API v3 accepted the key."
    return "unreachable", f"YouTube returned HTTP {code}."


def _test_reddit(client_id: str, secret: str) -> tuple[str, str]:
    if not (client_id and secret):
        return "invalid", "Both the Reddit client ID and secret are required."
    basic = base64.b64encode(f"{client_id}:{secret}".encode()).decode()
    req = urllib.request.Request(
        "https://www.reddit.com/api/v1/access_token",
        data=urllib.parse.urlencode({"grant_type": "client_credentials"}).encode(),
        headers={
            "User-Agent": settings.reddit_user_agent,
            "Authorization": f"Basic {basic}",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.load(resp)
        if data.get("access_token"):
            return "connected", "Reddit OAuth accepted the app."
        return "invalid", "Reddit returned no access token."
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403):
            return "invalid", f"Reddit rejected the app (HTTP {exc.code})."
        return "unreachable", f"Reddit returned HTTP {exc.code}."
    except Exception as exc:
        return "unreachable", f"Could not reach Reddit ({type(exc).__name__})."


def _test_rawg(key: str) -> tuple[str, str]:
    url = "https://api.rawg.io/api/games?" + urllib.parse.urlencode({"key": key, "page_size": "1"})
    code, err = _status_from_http(url, {"User-Agent": settings.reddit_user_agent})
    if code == 200:
        return "connected", "RAWG accepted the key."
    if code in (401, 403):
        return "invalid", f"RAWG rejected the key (HTTP {code})."
    if code is None:
        return "unreachable", f"Could not reach RAWG ({err})."
    return "unreachable", f"RAWG returned HTTP {code}."


def _test_brave(key: str) -> tuple[str, str]:
    url = "https://api.search.brave.com/res/v1/web/search?" + urllib.parse.urlencode(
        {"q": "test", "count": "1"}
    )
    code, err = _status_from_http(url, {
        "Accept": "application/json", "X-Subscription-Token": key,
    })
    if code == 200:
        return "connected", "Brave Search accepted the key."
    if code in (401, 403):
        return "invalid", f"Brave rejected the key (HTTP {code})."
    if code == 429:
        return "connected", "Key accepted; Brave rate-limited this test call."
    if code is None:
        return "unreachable", f"Could not reach Brave ({err})."
    return "unreachable", f"Brave returned HTTP {code}."


def _test_socialcrawl(key: str) -> tuple[str, str]:
    """Free balance check — 0 credits (docs/credits.md). Never logs the key."""
    if not key:
        return "untested", "No SocialCrawl API key saved."
    req = urllib.request.Request(
        "https://www.socialcrawl.dev/v1/credits/balance",
        headers={
            "x-api-key": key,
            "Accept": "application/json",
            "User-Agent": "clipdesk-research/0.2",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.load(resp)
        if not data.get("success"):
            return "invalid", "SocialCrawl rejected the key."
        balance = (data.get("data") or {}).get("balance")
        if balance is None:
            balance = data.get("credits_remaining")
        detail = "SocialCrawl accepted the key (0-credit balance check)."
        if balance is not None:
            detail = f"Connected. Balance: {balance} credits (connection test used 0)."
        return "connected", detail
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403):
            return "invalid", f"SocialCrawl rejected the key (HTTP {exc.code})."
        return "unreachable", f"SocialCrawl returned HTTP {exc.code}."
    except Exception as exc:
        return "unreachable", f"Could not reach SocialCrawl ({type(exc).__name__})."


def _json_call(method: str, url: str, key: str, body: dict | None = None):
    """(status, parsed body or None, error name). The key travels only in the
    Authorization header, never in the URL, and is never logged."""
    req = urllib.request.Request(
        url, method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={
            "Authorization": f"Bearer {key}",
            "Accept": "application/json",
            "Content-Type": "application/json",
            "User-Agent": "clipdesk-research/0.2",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return resp.status, json.loads(resp.read(200_000) or b"null"), ""
    except urllib.error.HTTPError as exc:
        return exc.code, None, ""
    except Exception as exc:  # URLError, timeout, TLS, bad JSON
        return None, None, type(exc).__name__


def _test_tavily(key: str) -> tuple[str, str]:
    """GET /usage: reads the key's usage, runs no search."""
    if not key:
        return "untested", "No Tavily API key saved."
    code, data, err = _json_call("GET", "https://api.tavily.com/usage", key)
    if code == 200:
        account = (data or {}).get("account") or {}
        used, limit = account.get("plan_usage"), account.get("plan_limit")
        if used is not None and limit is not None:
            return "connected", f"Tavily accepted the key ({used}/{limit} plan credits used)."
        return "connected", "Tavily accepted the key."
    if code in (401, 403):
        return "invalid", f"Tavily rejected the key (HTTP {code})."
    if code == 429:
        return "connected", "Key accepted; Tavily rate-limited this test call."
    if code is None:
        return "unreachable", f"Could not reach Tavily ({err})."
    return "unreachable", f"Tavily returned HTTP {code}."


def _test_exa(key: str) -> tuple[str, str]:
    """Exa publishes no free key check: this is one 1-result search, no contents."""
    if not key:
        return "untested", "No Exa API key saved."
    code, _data, err = _json_call("POST", "https://api.exa.ai/search", key,
                                  {"query": "test", "numResults": 1})
    if code == 200:
        return "connected", "Exa accepted the key (test used one 1-result search)."
    if code in (401, 403):
        return "invalid", f"Exa rejected the key (HTTP {code})."
    if code == 402:
        return "invalid", "Exa accepted the key but the account has no credits (HTTP 402)."
    if code == 429:
        return "connected", "Key accepted; Exa rate-limited this test call."
    if code is None:
        return "unreachable", f"Could not reach Exa ({err})."
    return "unreachable", f"Exa returned HTTP {code}."


def _test_firecrawl(key: str) -> tuple[str, str]:
    """GET /v2/team/credit-usage: reads the balance, scrapes nothing."""
    if not key:
        return "untested", "No Firecrawl API key saved."
    code, data, err = _json_call("GET", "https://api.firecrawl.dev/v2/team/credit-usage", key)
    if code == 200:
        remaining = ((data or {}).get("data") or {}).get("remainingCredits")
        if remaining is not None:
            return "connected", f"Connected. Remaining: {remaining} Firecrawl credits."
        return "connected", "Firecrawl accepted the key."
    if code in (401, 403):
        return "invalid", f"Firecrawl rejected the key (HTTP {code})."
    if code == 402:
        return "invalid", "Firecrawl accepted the key but the plan has no credits (HTTP 402)."
    if code == 429:
        return "connected", "Key accepted; Firecrawl rate-limited this test call."
    if code is None:
        return "unreachable", f"Could not reach Firecrawl ({err})."
    return "unreachable", f"Firecrawl returned HTTP {code}."


def _test_llm(key: str) -> tuple[str, str]:
    provider = (stored("llm_provider") or settings.llm_provider or "").lower()
    if provider != "openai":
        return "invalid", f"Provider is '{provider or 'unset'}'; choose OpenAI-compatible first."
    base_url = (stored("llm_base_url") or settings.llm_base_url or "").rstrip("/")
    model = stored("llm_model") or settings.llm_model
    if not (base_url and model):
        return "invalid", "Set the AI base URL and model first."
    body = {
        "model": model,
        "messages": [{"role": "user", "content": "Return JSON only."}],
        "temperature": 0,
        "response_format": {"type": "json_object"},
    }
    req = urllib.request.Request(
        f"{base_url}/chat/completions",
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}"},
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            resp.read()
        return "connected", f"{model} answered a test call."
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403):
            return "invalid", f"The provider rejected the key (HTTP {exc.code})."
        return "unreachable", f"The provider returned HTTP {exc.code}."
    except Exception as exc:
        return "unreachable", f"Could not reach the provider ({type(exc).__name__})."


def _test_longcat(key: str) -> tuple[str, str]:
    """GET /openai/v1/models: reads the model list, generates nothing."""
    if not key:
        return "untested", "No LongCat API key saved."
    code, _data, err = _json_call("GET", "https://api.longcat.chat/openai/v1/models", key)
    if code == 200:
        return "connected", "LongCat accepted the key."
    if code in (401, 403):
        return "invalid", f"LongCat rejected the key (HTTP {code})."
    if code == 429:
        return "connected", "Key accepted; LongCat rate-limited this test call."
    if code is None:
        return "unreachable", f"Could not reach LongCat ({err})."
    return "unreachable", f"LongCat returned HTTP {code}."


def run_test(name: str) -> tuple[str, str]:
    if name == "youtube":
        return _test_youtube(resolve("youtube"))
    if name in ("reddit_client", "reddit_secret"):
        status, detail = _test_reddit(resolve("reddit_client"), resolve("reddit_secret"))
        _write_status("reddit_client", status, detail)
        _write_status("reddit_secret", status, detail)
        return status, detail
    if name == "rawg":
        return _test_rawg(resolve("rawg"))
    if name == "brave":
        return _test_brave(resolve("brave"))
    if name == "socialcrawl":
        return _test_socialcrawl(resolve("socialcrawl"))
    if name == "tavily":
        return _test_tavily(resolve("tavily"))
    if name == "exa":
        return _test_exa(resolve("exa"))
    if name == "firecrawl":
        return _test_firecrawl(resolve("firecrawl"))
    if name == "llm":
        return _test_llm(resolve("llm"))
    if name == "longcat":
        return _test_longcat(resolve("longcat"))
    raise HTTPException(404, "unknown integration")


# --- provider usage (free endpoints only) -----------------------------------

_usage_cache: dict = {}
_USAGE_CACHE_SECONDS = 300.0


def _live_usage_one(name: str, key: str) -> dict:
    """Numbers from the provider's own usage endpoint. Every call here is free
    (no search, no scrape, 0 credits). Errors are classified, never raised."""
    from . import connectors

    if name == "socialcrawl":
        from . import socialcrawl as sc

        try:
            bal = sc.credits_balance()
        except sc.SocialCrawlError as exc:
            kind, reason = (connectors.classify_http("socialcrawl", exc.status)
                            if exc.status else ("error", str(exc)))
            return {"error_kind": kind, "error": reason}
        return {"remaining": bal.get("balance"), "unit": "credits",
                "top_up_url": bal.get("top_up_url") or bal.get("checkout_url")}
    url = {"tavily": "https://api.tavily.com/usage",
           "firecrawl": "https://api.firecrawl.dev/v2/team/credit-usage"}[name]
    code, data, err = _json_call("GET", url, key)
    if code is None:
        return {"error_kind": "unreachable", "error": f"Could not reach {name} ({err})."}
    if code != 200:
        kind, reason = connectors.classify_http(name, code)
        return {"error_kind": kind, "error": reason}
    if name == "tavily":
        account = (data or {}).get("account") or {}
        keyinfo = (data or {}).get("key") or {}
        used = account.get("plan_usage", keyinfo.get("usage"))
        limit = account.get("plan_limit", keyinfo.get("limit"))
        out = {"used": used, "limit": limit, "unit": "credits",
               "plan": account.get("current_plan")}
        if isinstance(used, (int, float)) and isinstance(limit, (int, float)):
            out["remaining"] = max(0, limit - used)
            if limit and used >= limit:
                out["error_kind"] = "credits_exhausted"
                out["error"] = "Tavily plan credits are used up for this billing period."
        return out
    remaining = ((data or {}).get("data") or {}).get("remainingCredits")
    out = {"remaining": remaining, "unit": "credits"}
    if remaining == 0:
        out["error_kind"] = "credits_exhausted"
        out["error"] = "Firecrawl has no credits left."
    return out


def live_usage() -> dict[str, dict]:
    """Free usage/balance reads for Tavily, Firecrawl and SocialCrawl (only
    those with a key), side by side, cached for five minutes. Exa publishes
    no free usage endpoint and YouTube none at all; both use the app ledger."""
    from concurrent.futures import ThreadPoolExecutor

    cached = _usage_cache.get("value")
    import time as _time

    if cached is not None and _time.monotonic() - _usage_cache.get("at", 0.0) < _USAGE_CACHE_SECONDS:
        return cached
    values = resolve_many(("tavily", "firecrawl", "socialcrawl"))
    todo = {n: v for n, v in values.items() if v}
    out: dict[str, dict] = {}
    if todo:
        with ThreadPoolExecutor(max_workers=len(todo)) as pool:
            futures = {n: pool.submit(_live_usage_one, n, v) for n, v in todo.items()}
            for name, future in futures.items():
                try:
                    out[name] = future.result(timeout=25)
                except Exception as exc:  # noqa: BLE001
                    out[name] = {"error_kind": "error", "error": type(exc).__name__}
    for name in out:
        out[name]["checked_at"] = __import__("datetime").datetime.now(
            __import__("datetime").timezone.utc).isoformat()
    _usage_cache["value"] = out
    _usage_cache["at"] = _time.monotonic()
    return out


# --- routes ----------------------------------------------------------------

@router.get("/admin/keys")
def list_keys():
    return status_list()


@router.get("/admin/keys/providers")
def provider_status(live: bool = False):
    """Every research provider: configured, last live result (HTTP status and
    plain reason), quota or credits, routing order and setup instructions.
    ``live=true`` also reads the providers' own free usage endpoints."""
    from . import connectors, web_research

    usage = live_usage() if live else (_usage_cache.get("value") or {})
    return {
        "providers": connectors.provider_overview(usage),
        "live_usage_checked": bool(live or usage),
        "routing": "free first: YouTube, RSS, GDELT; then SocialCrawl, Tavily, Exa, "
                   "Brave and Reddit when configured. While YouTube's quota is used up, "
                   "discovery goes to SocialCrawl (youtube platform), Tavily, Exa and RSS. "
                   "Audience problems for every topic also come from GitHub issues and "
                   "Stack Exchange (public APIs, no key, rate limited and cached). "
                   "Keyless SearXNG web discovery runs when SEARXNG_URL is set.",
        # Paid calls reserve the deployment's daily cap and the user's daily
        # share together (web_research.reserve_pair); see docs/provider-setup.md.
        "budgets": {p: {"daily_cap": web_research.daily_cap(p),
                        "user_daily_share": web_research.user_daily_share(p),
                        "per_run": web_research.per_run_cap(p)}
                    for p in web_research.PROVIDERS},
    }


@router.post("/admin/keys")
def save_key(request: Request, payload: dict):
    user = current_user(request)
    name = payload.get("name")
    value = payload.get("value")
    if name not in INTEGRATIONS:
        raise HTTPException(404, "unknown integration")
    if not isinstance(value, str) or not value.strip():
        raise HTTPException(422, "value required")
    value = value.strip()
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO integration_keys "
                "(name, value_encrypted, status, status_detail, tested_at, updated_at) "
                "VALUES (%s, %s, 'untested', NULL, NULL, now()) "
                "ON CONFLICT (name) DO UPDATE SET "
                "value_encrypted = EXCLUDED.value_encrypted, status = 'untested', "
                "status_detail = NULL, tested_at = NULL, updated_at = now()",
                (name, encrypt(settings.session_secret, value)),
            )
    audit(user["id"], "key.save", "integration", name, {})
    _invalidate_source_cache(name)
    return {"ok": True, "name": name, "masked": mask(value)}


@router.delete("/admin/keys/{name}")
def remove_key(request: Request, name: str):
    user = current_user(request)
    if name not in INTEGRATIONS:
        raise HTTPException(404, "unknown integration")
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE integration_keys SET value_encrypted = NULL, status = 'untested', "
                "status_detail = NULL, tested_at = NULL, updated_at = now() WHERE name = %s",
                (name,),
            )
    audit(user["id"], "key.remove", "integration", name, {})
    _invalidate_source_cache(name)
    return {"ok": True}


def _invalidate_source_cache(name: str) -> None:
    """A changed reddit/brave credential must be visible on the next research
    run, not after ``intelligence``'s own short cache window — never fatal."""
    if name in ("tavily", "exa", "firecrawl"):
        try:
            from . import web_research

            web_research.invalidate_cache()
        except Exception:
            pass
        return
    if name not in ("reddit_client", "reddit_secret", "brave", "socialcrawl"):
        return
    try:
        from . import connectors, intelligence

        intelligence._reddit_brave_cache.pop("value", None)
        intelligence._socialcrawl_cache.pop("value", None)
        connectors.invalidate_reddit_token()
    except Exception:
        pass


@router.post("/admin/keys/test")
def test_key(request: Request, payload: dict):
    user = current_user(request)
    name = payload.get("name")
    if name not in INTEGRATIONS:
        raise HTTPException(404, "unknown integration")
    status, detail = run_test(name)
    if name not in ("reddit_client", "reddit_secret"):
        _write_status(name, status, detail)
    audit(user["id"], "key.test", "integration", name, {"status": status})
    return {"ok": status == "connected", "status": status, "detail": detail}
