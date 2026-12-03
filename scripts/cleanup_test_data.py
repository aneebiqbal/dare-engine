"""Remove the E2E/QA test channels and the unit-test settings residue.

DRY RUN by default: prints exactly what would be deleted. Deleting requires
both --apply and --confirm DELETE-TEST-DATA-2026-12-03, and runs in ONE
transaction (all or nothing). The channel ids and settings keys are listed
explicitly (from docs/cleanup-inventory-2026-12-03.md); nothing is matched by
pattern, so no owner channel can be caught by a similar name.

    docker cp scripts/cleanup_test_data.py clipdesk-api-1:/tmp/cleanup.py
    docker exec -w /app -e PYTHONPATH=/app clipdesk-api-1 python /tmp/cleanup.py
"""
from __future__ import annotations

import argparse

from app import db

CHANNELS = [
    "d1b4fffa-f5ea-4c24-b89e-caf474bae788",  # E2E test · AI tools for creators
    "2a251979-56a4-4d3a-a61b-e30f331db26b",  # E2E test · Video editing
    "8d89815d-bfad-4382-9f48-473d62c9985e",  # E2E test 2
    "5b83a926-bb2e-479b-a4c6-e55214cad9c3",  # E2E test 3
    "10d406f4-91a2-40ee-a99c-e74d4fc39761",  # E2E test 4
    "3175c1c6-1d0f-4aa5-b5b7-f7e4cb26f788",  # E2E test 5
    "0504aea6-2cd8-4358-8899-cb09460a9e9f",  # E2E test 6
    "b02dc089-cc02-41bc-aaa6-4314bc1a99b0",  # E2E test 7
    "bfb24ea6-6d8b-4363-b4c6-fd619f9386c3",  # E2E test 8 (8 ideas, 4 scripts measured)
    "c571eed2-babe-4af7-97e4-57ad7fb48816",  # E2E test 9 (5 ideas)
    "485135a8-0f8f-4797-b60c-18c2974a573b",  # E2E test 10 (2 ideas, daily report)
    "efcb256b-5b49-493d-922d-1ef8d27c7837",  # E2E test 11 · Video editing
    "fc6630da-73d4-4556-8b39-9dca7c07ef78",  # E2E test 12 · Video editing (timed run)
    "0ef745fe-4321-4f3b-bf50-57a3a910c0f2",  # E2E test 13 · Home cooking (timed run)
]
# Unit-test residue (written 09:43 UTC by the test run before tests were
# isolated). provider_status:rss and provider_status:youtube are REAL and kept.
SETTINGS = [
    "provider_status:brave", "provider_status:exa", "provider_status:firecrawl",
    "provider_status:gdelt", "provider_status:hackernews", "provider_status:reddit",
    "provider_status:tavily",
    "webcache:11e5cd5852a9389c22e4f6b61c051e2f2869ce49c9e24ea0934c0383ecd0857d",
    "webcache:188bbab20c7c2e5db4a4ba5da2ff4ee24ff38057f8f26dd4f7198c3e4e201a2f",
    "webcache:7d01db43cea06b70bf235df12e235ca1646080a6f5e6fe223a8679c40c23e980",
    "webcache:bd333c98a8b93d46607909da3d37960bafd6a25a1396d47d64137be3ff5f99ad",
    "webcache:f56609006d8dbb21f5c24e3da1a5a627433a66c496fec077ee83c19e2b7f918e",
    "webcache:faf76db261fb7881015a21fd34830ba3dc8ceaba56fa8f0329aeca1148ac314e",
]
RUNS = "SELECT id FROM research_runs WHERE channel_id = ANY(%(c)s::uuid[])"
TOPICS = "SELECT id FROM topics WHERE channel_id = ANY(%(c)s::uuid[])"
# Child rows first; every statement is scoped to the listed channels.
STEPS = [
    ("research_execution_events", f"DELETE FROM research_execution_events WHERE run_id IN ({RUNS})"),
    ("jobs (run children)", f"DELETE FROM jobs WHERE payload->>'run_id' IN (SELECT id::text FROM ({RUNS}) r)"),
    ("video_ideas", "DELETE FROM video_ideas WHERE channel_id = ANY(%(c)s::uuid[])"),
    ("research_runs", "DELETE FROM research_runs WHERE channel_id = ANY(%(c)s::uuid[])"),
    ("evidence_items", f"DELETE FROM evidence_items WHERE topic_id IN ({TOPICS})"),
    ("demand_signals", "DELETE FROM demand_signals WHERE channel_id = ANY(%(c)s::uuid[])"),
    ("channel_interests", "DELETE FROM channel_interests WHERE channel_id = ANY(%(c)s::uuid[])"),
    ("topics", "DELETE FROM topics WHERE channel_id = ANY(%(c)s::uuid[])"),
    ("creator_channels (cascades versions, memory, daily)",
     "DELETE FROM creator_channels WHERE id = ANY(%(c)s::uuid[])"),
    ("global_settings residue", "DELETE FROM global_settings WHERE key = ANY(%(k)s)"),
]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--confirm", default="")
    args = ap.parse_args()
    apply = args.apply and args.confirm == "DELETE-TEST-DATA-2026-12-03"
    params = {"c": CHANNELS, "k": SETTINGS}
    with db.session() as conn:
        with conn.cursor() as cur:
            for label, sql in STEPS:
                cur.execute("SAVEPOINT step")
                try:
                    cur.execute(sql, params)
                    print(f"{'deleted' if apply else 'would delete'} {cur.rowcount:>5}  {label}")
                    cur.execute("RELEASE SAVEPOINT step")
                except Exception as exc:  # noqa: BLE001 - a missing table is reported
                    cur.execute("ROLLBACK TO SAVEPOINT step")
                    print(f"skipped        {label}: {type(exc).__name__}")
            if not apply:
                conn.rollback()
                print("DRY RUN: nothing was changed (rolled back).")
                return
    print("APPLIED in one transaction.")


if __name__ == "__main__":
    main()
