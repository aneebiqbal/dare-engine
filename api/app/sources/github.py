"""GitHub: problems people report against the subject's tools.

* Issues: REST ``GET /search/issues`` (https://docs.github.com/rest/search/search).
  Unauthenticated: 10 search requests a minute per IP; with a token: 30. The
  ``X-RateLimit-Remaining`` / ``X-RateLimit-Reset`` headers are read on every
  answer (not only on a refusal), ``Retry-After`` is honoured on a secondary
  limit, and the cooldown is shared with the older ``connectors``
  github_issues lane so both lanes together stay inside the limit.
* Discussions: only through GraphQL ``search(type: DISCUSSION)``, which
  GitHub serves to authenticated callers only. Used when an existing token is
  present in the environment (``GITHUB_TOKEN``, by reference: the value is
  read from the environment at call time, sent only in the Authorization
  header, never logged, stored or put in a URL). Without a token, discussions
  are skipped and reported as "needs a token".

Records are ``github_issues`` / ``github_discussions`` (social: an audience
report, never a source for a fact). Issue authors are not kept: the issue is
attributed to its repository and linked.
"""
from __future__ import annotations

import os
import re
import threading
import time
import urllib.error
import urllib.parse

from .. import connectors
from . import http

SEARCH_URL = "https://api.github.com/search/issues"
GRAPHQL_URL = "https://api.github.com/graphql"
UNAUTH_INTERVAL = 6.5     # 10 a minute, with margin
TOKEN_INTERVAL = 2.2      # 30 a minute, with margin
CACHE_SECONDS = 3600.0
_cache: dict[str, tuple[float, list[dict]]] = {}
_disc_lock = threading.Lock()


def token() -> str | None:
    """An existing GitHub token from the environment, or None. Never logged."""
    value = (os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN") or "").strip()
    return value or None


def _headers(tok: str | None) -> dict:
    out = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
    if tok:
        out["Authorization"] = f"Bearer {tok}"
    return out


def _cooldown(seconds: float) -> None:
    connectors._github_blocked_until = max(
        getattr(connectors, "_github_blocked_until", 0.0),
        time.monotonic() + max(5.0, min(float(seconds), 3600.0)))


def note_rate_headers(headers) -> None:
    """Hold the next search back when GitHub says the window is spent."""
    try:
        remaining = headers.get("X-RateLimit-Remaining") if headers is not None else None
        reset = headers.get("X-RateLimit-Reset") if headers is not None else None
        retry_after = headers.get("Retry-After") if headers is not None else None
    except Exception:  # noqa: BLE001
        return
    if retry_after:
        try:
            _cooldown(float(retry_after))
            return
        except ValueError:
            pass
    if remaining is not None and str(remaining).strip() == "0" and reset:
        try:
            _cooldown(float(reset) - time.time() + 1.0)
        except ValueError:
            _cooldown(60.0)


_TEMPLATE_LINE = re.compile(
    r"^\s*(#{1,6}\s|[-*]\s*\[[ xX]\]|_no response_|```|\|)|"
    r"^\s*(os|version|operating system|obs studio( version| log url| crash log url)?|"
    r"log url|crash log|platform|browser|gpu|cpu|hardware)\s*[:]", re.I)


def clean_body(markdown) -> str:
    """The reporter's own words: issue-template headings, checkboxes, empty
    template answers, code blocks, HTML comments and bare links removed."""
    text = re.sub(r"<!--.*?-->", " ", str(markdown or ""), flags=re.S)
    text = re.sub(r"```.*?```", " ", text, flags=re.S)
    lines = []
    for line in text.splitlines():
        if not line.strip() or _TEMPLATE_LINE.search(line):
            continue
        line = re.sub(r"https?://\S+", " ", line)
        if len(line.split()) < 2:
            continue
        lines.append(line.strip())
    return " ".join(" ".join(lines).split())


def issue_records(data: dict) -> list[dict]:
    out = []
    for item in (data or {}).get("items") or []:
        if not isinstance(item, dict) or item.get("pull_request"):
            continue
        link, title = item.get("html_url"), item.get("title")
        if not (link and title):
            continue
        body = clean_body(item.get("body"))
        record = connectors._record(
            "github_issues", "search.issues", link, str(title),
            external_id=str(item.get("id")) if item.get("id") else None,
            summary=body[:800] or None,
            published_at=item.get("created_at"),
        )
        reactions = (item.get("reactions") or {}).get("total_count")
        repo = str(item.get("repository_url") or "").rsplit("/repos/", 1)[-1] or None
        record.update({
            "authority": "social",
            "text": body[:1500],
            "comments": item.get("comments") if isinstance(item.get("comments"), int) else None,
            "reactions": reactions if isinstance(reactions, int) else None,
            "state": item.get("state"),
            "repository": repo,
            "labels": [str(lab.get("name")) for lab in (item.get("labels") or [])
                       if isinstance(lab, dict) and lab.get("name")][:6],
            "last_activity_at": item.get("updated_at"),
        })
        out.append(record)
    return out


def search_issues(terms: str, repos: list[str] | tuple[str, ...] = (), *,
                  since_days: int = 730, sort: str = "reactions",
                  per_page: int = 10, timeout: float = 8.0) -> list[dict]:
    """Issues (not PRs) whose title or body match ``terms`` in ``repos``."""
    words = " ".join(re.findall(r"[A-Za-z0-9][A-Za-z0-9+#.\-]*", terms or "")[:5])
    names = [r for r in repos if re.fullmatch(r"[\w.\-]+/[\w.\-]+", r or "")][:5]
    if not words and not names:
        return []
    since = time.strftime("%Y-%m-%d", time.gmtime(time.time() - since_days * 86400))
    q = (f"{words} " if words else "") + "is:issue" + "".join(f" repo:{r}" for r in names)
    q += f" created:>={since}"
    per_page = max(1, min(int(per_page), 30))
    cache_key = f"{q}|{sort}|{per_page}"
    hit = _cache.get(cache_key)
    if hit and time.monotonic() - hit[0] < CACHE_SECONDS:
        return connectors.copy_records(hit[1], reused=True)
    tok = token()
    lock = getattr(connectors, "_github_lock", None) or threading.Lock()
    with lock:
        if time.monotonic() < getattr(connectors, "_github_blocked_until", 0.0):
            connectors._status("github_issues", False, "rate limited; cooling down",
                               kind="rate_limited",
                               reason="GitHub's search limit is cooling down.")
            raise connectors.RateLimited("GitHub search rate limit: cooling down")
        interval = TOKEN_INTERVAL if tok else UNAUTH_INTERVAL
        wait = interval - (time.monotonic() - getattr(connectors, "_github_last_call", 0.0))
        if wait > 0:
            left = connectors.remaining_time()
            if left is not None and left < wait + 1.0:
                raise connectors.DeadlineExceeded("no time left for a paced GitHub search")
            time.sleep(wait)
        url = SEARCH_URL + "?" + urllib.parse.urlencode(
            {"q": q, "sort": sort, "order": "desc", "per_page": per_page})
        try:
            with connectors.call_scope("github_issues"):
                response = http.get(url, headers=_headers(tok), timeout=timeout,
                                    provider="github_issues")
        except urllib.error.HTTPError as exc:
            connectors._github_last_call = time.monotonic()
            note_rate_headers(exc.headers)
            if exc.code in (403, 429):
                if time.monotonic() >= getattr(connectors, "_github_blocked_until", 0.0):
                    _cooldown(120.0)
                connectors._status("github_issues", False, f"rate limited (http {exc.code})",
                                   http_status=exc.code, kind="rate_limited",
                                   reason="GitHub's search rate limit was reached.")
                raise connectors.RateLimited(f"GitHub search rate limit (HTTP {exc.code})") from None
            connectors._status("github_issues", False, f"http {exc.code}", http_status=exc.code)
            raise
        connectors._github_last_call = time.monotonic()
    note_rate_headers(response.headers)
    records = issue_records(response.json())
    connectors._status("github_issues", True, f"{len(records)} issue(s)")
    if len(_cache) > 300:
        _cache.clear()
    _cache[cache_key] = (time.monotonic(), records)
    return connectors.copy_records(records)


DISCUSSION_QUERY = """
query($q: String!, $n: Int!) {
  search(query: $q, type: DISCUSSION, first: $n) {
    nodes { ... on Discussion {
      title url createdAt updatedAt bodyText upvoteCount
      comments { totalCount }
      repository { nameWithOwner }
      answer { bodyText url }
    } }
  }
}
"""


def discussion_records(data: dict) -> list[dict]:
    nodes = (((data or {}).get("data") or {}).get("search") or {}).get("nodes") or []
    out = []
    for node in nodes:
        if not isinstance(node, dict) or not (node.get("url") and node.get("title")):
            continue
        body = " ".join(str(node.get("bodyText") or "").split())
        record = connectors._record(
            "github_discussions", "graphql.search", node["url"], str(node["title"]),
            summary=body[:800] or None, published_at=node.get("createdAt"))
        answer = node.get("answer") or {}
        record.update({
            "authority": "social", "text": body[:1500],
            "comments": (node.get("comments") or {}).get("totalCount"),
            "reactions": node.get("upvoteCount"),
            "repository": (node.get("repository") or {}).get("nameWithOwner"),
            "last_activity_at": node.get("updatedAt"),
        })
        if answer.get("bodyText"):
            record["answers"] = [{"text": " ".join(answer["bodyText"].split())[:600],
                                  "accepted": True, "score": None,
                                  "link": answer.get("url") or node["url"]}]
        out.append(record)
    return out


def search_discussions(terms: str, repos: list[str] | tuple[str, ...] = (), *,
                       first: int = 10, timeout: float = 8.0) -> list[dict]:
    """Discussions matching ``terms`` (GraphQL; needs a token). Without a token
    raises ``PermissionError`` so the caller reports "needs a token"."""
    tok = token()
    if not tok:
        raise PermissionError("GitHub Discussions search needs a token (GraphQL)")
    words = " ".join(re.findall(r"[A-Za-z0-9][A-Za-z0-9+#.\-]*", terms or "")[:5])
    names = [r for r in repos if re.fullmatch(r"[\w.\-]+/[\w.\-]+", r or "")][:5]
    q = (words + " " if words else "") + " ".join(f"repo:{r}" for r in names)
    if not q.strip():
        return []
    from .. import web_research

    with _disc_lock, connectors.call_scope("github_discussions"):
        data = web_research._post_json(
            GRAPHQL_URL, {"query": DISCUSSION_QUERY, "variables": {"q": q.strip(), "n": first}},
            tok, timeout, "github_discussions")
    records = discussion_records(data)
    connectors._status("github_discussions", True, f"{len(records)} discussion(s)")
    return records
