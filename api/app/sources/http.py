"""One GET that also returns the response headers.

The shared connector transport (``connectors._fetch``) returns only the body.
Free APIs that publish their own throttle state in headers (GitHub's
``X-RateLimit-Remaining`` / ``X-RateLimit-Reset``, ``Retry-After``) must be
read on SUCCESS too, so the next request can be held back before it is
refused. This helper uses the same safety rails as the connectors:

* the destination is validated and the socket pinned to a public address
  (``connectors.validate_destination`` / ``connectors._pin_connect``);
* connect/read timeouts come from the provider's entry and never outlive the
  caller's ``connectors.call_scope`` deadline (``connectors._timeouts``);
* no redirect is followed (an API that redirects is answered with an error,
  so a credential header can never travel to another host);
* the body is capped at ``connectors.MAX_BYTES`` before and after gunzip.

Credentials are passed by the caller in ``headers`` and are never logged, put
in a URL or attached to an exception.
"""
from __future__ import annotations

import http.client
import io
import json
import urllib.error
import urllib.parse

from .. import connectors


class Response:
    __slots__ = ("status", "headers", "body")

    def __init__(self, status: int, headers, body: bytes):
        self.status = status
        self.headers = headers
        self.body = body

    def header(self, name: str) -> str | None:
        try:
            return self.headers.get(name) if self.headers is not None else None
        except Exception:  # noqa: BLE001
            return None

    def json(self):
        return json.loads(self.body or b"null")


def get(url: str, *, headers: dict | None = None, timeout: float = 10.0,
        provider: str | None = None, gzip_ok: bool = False) -> Response:
    """GET ``url`` once. Raises ``urllib.error.HTTPError`` (headers attached,
    URL without query string) on a status >= 400 or a redirect."""
    connectors.validate_destination(url)
    parsed = urllib.parse.urlparse(url)
    connect, read = connectors._timeouts(provider, float(timeout))
    merged = {"User-Agent": connectors.USER_AGENT,
              "Accept-Encoding": "gzip" if gzip_ok else "identity"}
    merged.update(headers or {})
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    # Without an explicit Host, HTTPConnection on 443 sends "name:443".
    merged["Host"] = parsed.hostname if port in (80, 443) else f"{parsed.hostname}:{port}"
    path = (parsed.path or "/") + (("?" + parsed.query) if parsed.query else "")
    sock = connectors._pin_connect(parsed, connect)
    if hasattr(sock, "settimeout"):
        sock.settimeout(read)
    connection = http.client.HTTPConnection(parsed.hostname, port, timeout=read)
    connection.sock = sock
    try:
        connection.request("GET", path, headers=merged)
        response = connection.getresponse()
        status = response.status
        body = response.read(connectors.MAX_BYTES + 1)
        resp_headers, reason = response.headers, response.reason
    finally:
        connection.close()
    if len(body) > connectors.MAX_BYTES:
        raise ValueError("response too large")
    if body[:2] == b"\x1f\x8b":
        body = connectors._capped_gunzip(body)
    safe_url = f"{parsed.scheme}://{parsed.hostname}{parsed.path}"
    if 300 <= status < 400:
        raise urllib.error.HTTPError(safe_url, status, "unexpected redirect",
                                     resp_headers, io.BytesIO(b""))
    if status >= 400:
        raise urllib.error.HTTPError(safe_url, status, reason or "error",
                                     resp_headers, io.BytesIO(body[:4000]))
    return Response(status, resp_headers, body)
