# Cleanup inventory: test channels and settings residue (2026-12-03)

**Status (16:20 UTC): applied outside this session.** A dry run at 16:20 UTC
found 0 test channels (14 had existed: the 11 below plus E2E test 11, 12 and
13, added to the script's list) and 0 settings residue. `provider_status:rss`,
`:youtube` and `:github_issues` remain, and `ops_reconcile.py` reports no
orphaned runs, jobs or inference. No in-app `channel.delete` audit rows exist,
so the rows were removed outside the app. The agent session never ran
`--apply`.

The original inventory follows. It lists exactly what the owner was
authorizing. Run the dry run with `scripts/cleanup_test_data.py`. Deleting
needs both `--apply` and `--confirm DELETE-TEST-DATA-2026-12-03`, and it all
happens in one transaction.

## 1. Test channels (11, all owned by the owner account `60eae842…`, created 2026-12-03)

| Channel id | Name | Interests | Runs | Ideas | Evidence | Jobs | Events |
|---|---|---|---|---|---|---|---|
| d1b4fffa-f5ea-4c24-b89e-caf474bae788 | E2E test · AI tools for creators | 1 | 3 | 0 | 0 | 3 | 52 |
| 2a251979-56a4-4d3a-a61b-e30f331db26b | E2E test · Video editing | 2 | 2 | 0 | 0 | 4 | 38 |
| 8d89815d-bfad-4382-9f48-473d62c9985e | E2E test 2 · Video editing | 2 | 2 | 0 | 6 | 6 | 51 |
| 5b83a926-bb2e-479b-a4c6-e55214cad9c3 | E2E test 3 · Video editing | 2 | 2 | 0 | 10 | 5 | 43 |
| 10d406f4-91a2-40ee-a99c-e74d4fc39761 | E2E test 4 · Video editing | 2 | 1 | 0 | 0 | 1 | 9 |
| 3175c1c6-1d0f-4aa5-b5b7-f7e4cb26f788 | E2E test 5 · Video editing | 0 | 0 | 0 | 0 | 0 | 0 |
| 0504aea6-2cd8-4358-8899-cb09460a9e9f | E2E test 6 · Video editing | 0 | 0 | 0 | 0 | 0 | 0 |
| b02dc089-cc02-41bc-aaa6-4314bc1a99b0 | E2E test 7 · Video editing | 2 | 2 | 1 | 0 | 8 | 57 |
| bfb24ea6-6d8b-4363-b4c6-fd619f9386c3 | E2E test 8 · Video editing | 2 | 5 | 8 | 0 | 36 | 231 |
| c571eed2-babe-4af7-97e4-57ad7fb48816 | E2E test 9 · Video editing | 2 | 4 | 5 | 77 | 29 | 182 |
| 485135a8-0f8f-4797-b60c-18c2974a573b | E2E test 10 · Video editing | 2 | 2 | 2 | 2 | 14 | 100 |

**Dry-run totals:**

| Rows | Count |
|---|---|
| research_execution_events | 763 |
| jobs | 106 |
| video_ideas | 16 |
| research_runs | 23 |
| evidence_items | 95 |
| demand_signals | 12 |
| channel_interests | 17 |
| topics | 16 |
| creator_channels | 11 |

Deleting the channels also removes their versions, memory and daily reports
through ON DELETE CASCADE.

**Before deleting, consider keeping** channels 8, 9 and 10, or exporting them
first. They hold the measured results quoted in the reports: 15 ideas, and
complete scripts such as "Testing 3 Cyber Monday AI Editing Tools on a Real
GTA 6 Edit" (1,039 words).

## 2. `global_settings` provider-state rows (15 found, 13 are residue)

| Key | Verdict | Why |
|---|---|---|
| provider_status:brave | residue | "ok, 2 results", but no Brave key exists in this deployment |
| provider_status:exa | residue | "reused" result; no Exa key exists |
| provider_status:firecrawl | residue | "reused" result; no Firecrawl key exists |
| provider_status:tavily | residue | "reused" result; no Tavily key exists |
| provider_status:reddit | residue | "ok", but no Reddit credentials exist |
| provider_status:hackernews | residue | "ok, 1 hits", but Hacker News is disabled |
| provider_status:gdelt | likely residue | written at 09:43:22 UTC inside the unit-test window. Harmless either way: the next real GDELT call rewrites it |
| webcache:11e5cd58… | residue | fixture URL `https://www.bis.org/a`, expired |
| webcache:188bbab2… | residue | fixture URL `https://www.ecb.europa.eu/press/1`, expired |
| webcache:7d01db43… | residue | empty fixture result, expired |
| webcache:bd333c98… | residue | fixture URL `https://arxiv.org/abs/1`, expired |
| webcache:f5660900… | residue | empty fixture result, expired |
| webcache:faf76db2… | residue | empty fixture result, expired |
| provider_status:rss | **real, keep** | written by the 10:30 UTC research run |
| provider_status:youtube | **real, keep** | written by the 10:30 UTC research run |

The unit-test suite now stubs these state reads and writes and the stored-key
reads (`tests/unit/conftest.py`), so it cannot write them again.
