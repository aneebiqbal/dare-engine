import { NextRequest, NextResponse } from "next/server";

import { clearApiCache } from "@/lib/api";

const API = process.env.API_URL ?? "http://api:8000";

/** Same-origin proxy so the session cookie stays on the web origin. */
async function proxy(req: NextRequest, method: string) {
  const path = req.nextUrl.pathname.replace(/^\/api/, "") + req.nextUrl.search;
  if (method !== "GET" && method !== "HEAD") clearApiCache();
  const headers: Record<string, string> = {};
  const cookie = req.headers.get("cookie");
  if (cookie) headers["Cookie"] = cookie;
  const contentType = req.headers.get("content-type");
  if (contentType) headers["Content-Type"] = contentType;
  const csrf = req.headers.get("x-csrf-token");
  if (csrf) headers["X-CSRF-Token"] = csrf;
  // Mac workers authenticate with a bearer token (and a Cloudflare-safe twin
  // header). Without these, /worker/connect succeeds but heartbeat/claim get
  // 401 because the token never reached the API.
  const authorization = req.headers.get("authorization");
  if (authorization) headers["Authorization"] = authorization;
  const workerToken = req.headers.get("x-clipdesk-worker-token");
  if (workerToken) headers["X-Clipdesk-Worker-Token"] = workerToken;
  const userAgent = req.headers.get("user-agent");
  if (userAgent) headers["User-Agent"] = userAgent;
  // Media seeking depends on byte ranges: without forwarding the request's
  // Range and the upstream's Accept-Ranges/Content-Range, Chromium marks the
  // video unseekable and the editor's timeline cannot map source time.
  const range = req.headers.get("range");
  if (range) headers["Range"] = range;
  const ifNoneMatch = req.headers.get("if-none-match");
  if (ifNoneMatch) headers["If-None-Match"] = ifNoneMatch;
  // Per-user rate limits and the failed-login counter need the real client
  // address; without it every browser user shared one bucket (the web
  // server's). Only the entry appended by the nearest proxy (the rightmost) is
  // trusted — values a browser put earlier in the header are ignored.
  const forwarded = req.headers.get("x-forwarded-for");
  const nearest = forwarded?.split(",").map((v) => v.trim()).filter(Boolean).pop()
    ?? req.headers.get("x-real-ip")?.trim();
  if (nearest && /^[0-9a-fA-F:.]{3,45}$/.test(nearest)) headers["X-Forwarded-For"] = nearest;

  const body = method === "GET" || method === "HEAD" ? undefined : await req.arrayBuffer();
  // The browser closing the page aborts the upstream request too, so a live
  // event stream never leaks an API connection.
  const res = await fetch(`${API}${path}`, {
    method, headers, body, cache: "no-store", signal: req.signal,
  });

  const out = new Headers();
  const ct = res.headers.get("content-type");
  if (ct) out.set("Content-Type", ct);
  // A few upstream headers are security-relevant (the invention preview's
  // strict CSP, no-store, nosniff). Forward them when the API sets them.
  for (const name of ["content-security-policy", "cache-control",
                      "x-content-type-options", "accept-ranges", "content-range",
                      "content-length", "etag", "last-modified", "content-disposition"]) {
    const value = res.headers.get(name);
    if (value) out.set(name, value);
  }
  for (const c of res.headers.getSetCookie?.() ?? []) out.append("Set-Cookie", c);

  // Server-sent events are streamed through as they arrive; buffering them
  // would hold an endless response forever and the browser would see nothing.
  if (ct && ct.includes("text/event-stream") && res.body) {
    out.set("Cache-Control", "no-cache, no-transform");
    out.set("X-Accel-Buffering", "no");
    return new NextResponse(res.body, { status: res.status, headers: out });
  }

  // A response with one of these statuses must not carry a body; constructing
  // one with a body throws, which turned every upstream 204 into a 500.
  if (res.status === 204 || res.status === 205 || res.status === 304) {
    return new NextResponse(null, { status: res.status, headers: out });
  }
  return new NextResponse(await res.arrayBuffer(), { status: res.status, headers: out });
}

export const GET = (r: NextRequest) => proxy(r, "GET");
export const POST = (r: NextRequest) => proxy(r, "POST");
export const PATCH = (r: NextRequest) => proxy(r, "PATCH");
export const PUT = (r: NextRequest) => proxy(r, "PUT");
export const DELETE = (r: NextRequest) => proxy(r, "DELETE");
