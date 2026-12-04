---
name: Topic discovery
version: 1.0.0
summary: Scans release, news and social lanes and builds deterministic, channel-relevant topic suggestions.
model: none
---

# Topic discovery

`topic-discovery` · v1.0.0 · none.

## What it decides

Which new topics a channel could cover. `api/app/topic_discovery.py:build_suggestions` groups scanned items and rejects the ones that are stale, vague, roundups or build tags.

## Inputs

scanned items, channel context, now, timezone, limit, existing and dismissed sets

## Outputs

(suggestions, rejected); every rejection carries a reason

## Model routing

none

## Evidence requirements

release atoms, changelogs, GDELT, GitHub issues, YouTube and SocialCrawl lanes

## Validation rules

stale/roundup/vague/build-tag/prerelease filtering, subject fit, repeats_known

## Failure handling

zero suggestions is status empty or failed, never a padded list

## Known limitations

release-line focus; a topic with no versioned release or news item is not discovered here.

## Success metrics

suggestions per scan, rejection reasons

## Fixtures

tests/unit/test_channel_research.py, tests/unit/test_daily_discovery_originality.py

Code target: `app.topic_discovery:build_suggestions`.
