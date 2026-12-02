// Old deep links from the pre-reset navigation. The page files still exist
// (safe retirement); these only send visitors to the page's new home.
const to = (source, destination) => ({ source, destination, permanent: false });

/** @type {import('next').NextConfig} */
const nextConfig = {
  output: "standalone",
  reactStrictMode: true,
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
      to("/admin", "/"),
      to("/today", "/"),
      to("/director", "/production"),
      to("/admin/topics", "/research"),
      to("/admin/ideas", "/research"),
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
