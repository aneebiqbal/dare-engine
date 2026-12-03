"""Per-IP rate limiting (polls: per session, with a per-IP ceiling).

Login already counts failures per email and per IP; this adds a general ceiling
so one client cannot hold a worker or scrape the public pages. The budget is
deliberately small on `/auth/` and on mutating `/admin/` requests, where a
script does the most damage. Admin reads share the general budget because the
Models page polls them; the health check is never throttled (a load balancer
must be able to probe a busy container).

`X-Forwarded-For` is honoured only when the direct peer is a proxy on a
loopback or private address (the Next.js same-origin proxy, a container
network, a local Caddy). A caller that reaches the API port directly from a
public address cannot pick its own rate-limit bucket by sending the header.
Behind a trusted proxy the first hop is the client address, so the proxy must
set the header itself rather than pass a browser-supplied one through.
"""
from __future__ import annotations

import hashlib
import ipaddress
import threading
import time

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse


class SlidingWindow:
    """A fixed-count sliding window per key. Pure, so it is unit-testable."""

    def __init__(self, limit: int, window_seconds: float):
        self.limit = limit
        self.window_seconds = window_seconds
        self._hits: dict[str, list[float]] = {}
        self._lock = threading.Lock()

    # Keys with no hit inside the window are dropped once the table grows past
    # this, so many distinct clients cannot grow it without bound.
    MAX_KEYS = 10_000

    def allow(self, key: str, now: float | None = None) -> bool:
        now = time.time() if now is None else now
        with self._lock:
            if len(self._hits) > self.MAX_KEYS:
                self._hits = {
                    k: v for k, v in self._hits.items()
                    if v and now - v[-1] < self.window_seconds
                }
            hits = [t for t in self._hits.get(key, []) if now - t < self.window_seconds]
            if len(hits) >= self.limit:
                self._hits[key] = hits
                return False
            hits.append(now)
            self._hits[key] = hits
            return True


def _trusted_networks() -> list:
    """Explicitly configured proxies (TRUSTED_PROXIES, comma-separated CIDRs).
    Default: loopback only. A private address is NOT trusted just for being
    private: any client on the same network could otherwise pick its own
    rate-limit bucket and lockout counter."""
    try:
        from .config import settings

        raw = getattr(settings, "trusted_proxies", "") or ""
    except Exception:  # noqa: BLE001
        raw = ""
    nets = []
    for part in (raw or "127.0.0.1/32,::1/128").split(","):
        part = part.strip()
        if not part:
            continue
        try:
            nets.append(ipaddress.ip_network(part, strict=False))
        except ValueError:
            continue
    return nets


def _trusted_proxy(peer: str | None) -> bool:
    """A peer whose X-Forwarded-For may be believed: one of TRUSTED_PROXIES.
    No peer at all (a Unix socket behind a local proxy) counts as trusted."""
    if peer is None:
        return True
    try:
        ip = ipaddress.ip_address(peer)
    except ValueError:
        return False
    return any(ip in net for net in _trusted_networks())


def client_ip(request) -> str:
    """The client address. X-Forwarded-For is read right to left, skipping
    trusted proxies; the first untrusted hop is the client. Entries a browser
    put further left are never reached."""
    peer = request.client.host if request.client else None
    forwarded = request.headers.get("x-forwarded-for")
    if not (forwarded and _trusted_proxy(peer)):
        return peer or "unknown"
    hops = [h.strip() for h in forwarded.split(",") if h.strip()]
    for hop in reversed(hops):
        if not _trusted_proxy(hop):
            return hop
    return hops[0] if hops else (peer or "unknown")


POLL_PREFIXES = (
    "/dashboard", "/me", "/research/sources", "/system/status", "/tours",
    "/ideas/feed", "/settings", "/channels", "/projects", "/clips",
    "/creator/my-work", "/platforms", "/production/board",
)


# Status reads a page polls while work runs, matched as /ideas/{id}/<suffix>:
# Script Studio polls /studio every 2 s and "Research more" polls /deepen
# every 3 s. On the 60/min general budget the two together left one user
# about 10 requests a minute for everything else.
POLL_IDEA_SUFFIXES = ("/studio", "/deepen")


def _is_poll(method: str, path: str) -> bool:
    if method != "GET":
        return False
    if path.startswith(POLL_PREFIXES):
        return True
    return path.startswith("/ideas/") and path.endswith(POLL_IDEA_SUFFIXES)


DEVICE_PREFIXES = ("/worker/jobs/", "/worker/heartbeat")


def poll_identity(request) -> str | None:
    """Who a poll belongs to, for its budget: the session cookie, or a bearer
    token (API token, device token), hashed. None = unauthenticated.

    No database lookup: the identity is only a bucket name. A forged or
    expired credential gets its own bucket but is refused by the route, and
    every bucket of one address shares that address's ceiling, so minting
    cookies buys nothing."""
    try:
        from .config import settings

        cookie_name = settings.session_cookie
    except Exception:  # noqa: BLE001
        cookie_name = "clipdesk_session"
    cookies = getattr(request, "cookies", None) or {}
    token = cookies.get(cookie_name) if hasattr(cookies, "get") else None
    if not token:
        header = (getattr(request, "headers", None) or {}).get("authorization") or ""
        if header.lower().startswith("bearer "):
            token = header[7:].strip()
    if not token:
        return None
    return "id:" + hashlib.sha256(token.encode("utf-8", "replace")).hexdigest()[:32]


class RateLimitMiddleware(BaseHTTPMiddleware):
    def __init__(
        self,
        app,
        limit: int = 60,
        window_seconds: float = 60,
        auth_limit: int = 10,
        poll_limit: int = 300,
        clock=time.time,
        poll_ip_limit: int | None = None,
    ):
        super().__init__(app)
        self.window_seconds = window_seconds
        self.general = SlidingWindow(limit, window_seconds)
        # Read-only dashboard/inspector polling is legitimate and frequent; it
        # gets its own budget so a live page is never throttled into "device
        # status could not be refreshed". Mutating and auth routes stay strict.
        # D13 (Agent A): the budget is per signed-in session (or bearer
        # token), so several creators behind one office/NAT address no longer
        # share 300 polls a minute (at ~85 polls a minute per open app, the
        # 4th creator on one IP was refused 60 % of polls). Unauthenticated
        # polls keep the per-IP budget, and every address has a ceiling.
        self.poll = SlidingWindow(poll_limit, window_seconds)
        ceiling = poll_ip_limit if poll_ip_limit is not None else poll_limit * 5
        self.poll_ip = SlidingWindow(max(poll_limit, int(ceiling)), window_seconds)
        self.auth = SlidingWindow(auth_limit, window_seconds)
        self._clock = clock

    def _allow_poll(self, request, ip: str, now: float) -> bool:
        identity = poll_identity(request)
        if identity is None:
            return self.poll.allow(ip, now)
        return self.poll.allow(identity, now) and self.poll_ip.allow(ip, now)

    async def dispatch(self, request, call_next):
        path = request.url.path
        if path.startswith("/healthz"):
            return await call_next(request)
        key = client_ip(request)
        strict = path.startswith("/auth/") or (
            path.startswith("/admin/") and request.method != "GET"
        )
        if _is_poll(request.method, path) or path.startswith(DEVICE_PREFIXES):
            # A paired device's job protocol (claim, renew, live output,
            # complete) is token-authenticated and chatty by design; sharing
            # the 60/min general budget would 429 a generating Mac. Pairing
            # itself is not in DEVICE_PREFIXES and stays strict.
            allowed = self._allow_poll(request, key, self._clock())
        else:
            allowed = (self.auth if strict else self.general).allow(key, self._clock())
        if not allowed:
            return JSONResponse(
                status_code=429,
                content={
                    "detail": "too many requests; try again later",
                    "error": {"status": 429, "message": "too many requests"},
                },
                headers={"Retry-After": str(int(self.window_seconds))},
            )
        return await call_next(request)
