"""Free-first audience sources for topic research (round 4, agent C).

Each module returns normalized connector records (``connectors._record``)
with a few source-specific fields (``site``, ``text``, engagement counts,
``answers``/``replies``, attribution). Every request goes through the shared
SSRF-guarded transport, the provider's connect/read timeouts and the caller's
``connectors.call_scope`` deadline.

    stackexchange  api.stackexchange.com v2.3, keyless (300/day per IP),
                   backoff/throttle/quota-floor honoured, CC BY-SA attribution
    github         REST issue search (keyless 10/min; token by reference 30/min),
                   rate-limit headers honoured; Discussions via GraphQL only
                   with a token
    feeds          community-forum and official RSS/Atom feeds, robots.txt
                   checked per host; Discourse topic feeds for replies
    searxng        OPTIONAL, disabled unless the owner sets SEARXNG_URL to an
                   instance they run (AGPL-3.0 software, not bundled)
    extract        local main-text extraction (trafilatura when installed)
    catalog        subject -> sites, repos, feeds, tools
    plan           research planning: lens query templates (+ <= 1 model call)

Evaluation notes (licences, terms, measured latency/quality, Google Trends,
Keyword Planner): docs/research-sources-evaluation.md.
"""

REGISTRY = {
    "stackexchange": {"keyless": True, "default": True,
                      "terms": "https://stackoverflow.com/legal/api-terms-of-use",
                      "licence": "CC BY-SA 4.0 content; attribution required"},
    "github_issues": {"keyless": True, "default": True,
                      "terms": "https://docs.github.com/site-policy/github-terms/github-terms-of-service",
                      "licence": "user content; quoted briefly with a link"},
    "github_discussions": {"keyless": False, "default": False,
                           "terms": "needs an existing token (GraphQL)"},
    "forum": {"keyless": True, "default": True,
              "terms": "publisher RSS/Atom feeds; robots.txt checked per host"},
    "searxng": {"keyless": True, "default": False,
                "terms": "owner-run instance only (SEARXNG_URL); upstream engines' terms apply"},
}
