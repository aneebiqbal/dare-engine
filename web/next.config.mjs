// Old deep links from the pre-reset navigation. The page files still exist
// (safe retirement); these only send visitors to the page's new home.
const to = (source, destination) => ({ source, destination, permanent: false });

/** @type {import('next').NextConfig} */
const nextConfig = {
  output: "standalone",
  reactStrictMode: true,
  // Security headers on every page. Scripts and styles allow 'unsafe-inline'
  // because Next.js hydration and the theme bootstrap are inline; everything
  // else is same-origin. Images may come from https (channel avatars, YouTube
  // thumbnails). Framing is refused outright.
  async headers() {
    const dev = process.env.NODE_ENV !== "production";
    const csp = [
      "default-src 'self'",
      `script-src 'self' 'unsafe-inline'${dev ? " 'unsafe-eval'" : ""}`,
      "style-src 'self' 'unsafe-inline'",
      "img-src 'self' data: blob: https:",
      "media-src 'self' blob:",
      "font-src 'self' data:",
      `connect-src 'self'${dev ? " ws: wss:" : ""}`,
      "frame-ancestors 'none'",
      "base-uri 'self'",
      "form-action 'self'",
      "object-src 'none'",
    ].join("; ");
    return [
      {
        source: "/:path*",
        headers: [
          { key: "Content-Security-Policy", value: csp },
          { key: "X-Content-Type-Options", value: "nosniff" },
          { key: "X-Frame-Options", value: "DENY" },
          { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
          { key: "Permissions-Policy", value: "camera=(), microphone=(self), geolocation=(), payment=()" },
          { key: "Strict-Transport-Security", value: "max-age=31536000; includeSubDomains" },
        ],
      },
      // The Creative Workshop previews its generated demonstration in an iframe.
      // The preview is untrusted generated code, so it gets the strict CSP: no
      // network, no external resources, inline script/style only, and it may be
      // framed by this origin alone. The iframe also carries sandbox="allow-scripts",
      // which gives it an opaque origin.
      {
        source: "/api/execution/workshop-preview/:path*",
        headers: [
          { key: "Content-Security-Policy", value:
            "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:; connect-src 'none'; frame-ancestors 'self'; base-uri 'none'" },
          { key: "X-Frame-Options", value: "SAMEORIGIN" },
        ],
      },
    ];
  },
  async redirects() {
    return [
      // /create?idea=… was the idea detail; /create?channel=… a channel's ideas.
      {
        source: "/create",
        has: [{ type: "query", key: "idea", value: "(?<idea>[^/&]+)" }],
        destination: "/research/ideas/:idea",
        permanent: false,
      },
      {
        source: "/create",
        has: [{ type: "query", key: "channel", value: "(?<channel>[^/&]+)" }],
        destination: "/research?channel_id=:channel",
        permanent: false,
      },
      to("/create", "/"),
      to("/today", "/"),
      // /director is the creator's project destination (Mission 008); the old
      // operations board lives in the production page's team panel.
      // The admin command center consolidated these pages into ten sections.
      to("/admin", "/admin/overview"),
      to("/admin/topics", "/admin/research"),
      to("/admin/ideas", "/admin/content?tab=ideas"),
      to("/admin/projects", "/admin/content?tab=projects"),
      to("/admin/long-form", "/admin/content?tab=long-form"),
      to("/admin/calendar", "/admin/content?tab=calendar"),
      to("/admin/studio", "/admin/content?tab=studio"),
      to("/admin/users", "/admin/creators"),
      to("/admin/invites", "/admin/creators?tab=invites"),
      to("/admin/jobs", "/admin/brain"),
      to("/admin/local-workers", "/admin/models?tab=devices"),
      to("/admin/ai", "/admin/analytics"),
      to("/admin/setup", "/admin/tools"),
      to("/admin/platform-rules", "/admin/system?tab=rules"),
      to("/admin/templates", "/admin/system?tab=templates"),
      to("/admin/audit", "/admin/system?tab=audit"),
      to("/admin/wizard", "/admin/system?tab=wizard"),
      to("/admin/games", "/"),
      to("/admin/games/:id", "/"),
      to("/admin/pool", "/production"),
      to("/missions/:id", "/"),
      to("/leaderboard", "/"),
      to("/live", "/production"),
      to("/remote", "/production"),
      to("/history", "/production"),
      to("/results", "/production"),
    ];
  },
};

export default nextConfig;
