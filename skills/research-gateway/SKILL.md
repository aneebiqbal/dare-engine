---
name: Research gateway
version: 1.0.0
summary: One typed, bounded entry point to every research source, free first; paid only on explicit opt-in.
model: none
---

# Research gateway

`research-gateway` · v1.0.0 · none.

## What it decides

Which provider answers a research operation, in the order LOCAL → KEYLESS →
FREE_QUOTA → OPTIONAL_PAID → AUTHORIZATION_REQUIRED, and when to stop asking.
`api/app/research_gateway.py:execute` runs the operation;
`api/app/research_registry.py:route` chooses the providers.

## Operations

search_web, search_domain, discover_feeds, read_feed, fetch_document,
extract_document, search_questions, search_repositories, search_releases,
discover_trends, search_video_metadata, retrieve_permitted_comments,
verify_source, research_question, research_topic.
`GET /research/gateway/operations` lists each one's input schema, timeout,
quota, retry, cache and URL policy.

## How a skill calls it

```python
from app import research_gateway as gw
session = gw.ResearchSession(origin="skill", user_id=user["id"])
found = gw.execute("search_questions", {"query": "export stutter"}, session=session, user=user)
page = gw.execute("extract_document", {"url": found.items[0].url}, session=session, user=user)
```

A skill may fetch only URLs that an earlier result in the same session
returned. A model-invented URL is refused with `policy_refused`.

## Outputs

`GatewayResult`: status (complete | partial | empty | unavailable | invalid),
items with source identity, `retrieved_at` and `published_at`, an optional
document, and one outcome per provider (ok, empty, failed with `error_kind`,
or skipped with the reason).

## Evidence requirements

Paid providers need `RESEARCH_GATEWAY_ALLOW_PAID=true` and `allow_paid` on the
request. Restricted platforms need the provider named in `authorized`.
SearXNG needs a private `SEARXNG_URL` (see `deploy/searxng/`).
