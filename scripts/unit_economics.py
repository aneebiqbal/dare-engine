"""Adjustable Clipdesk operating-cost model (assumptions explicit, nothing provisioned).

    .venv/bin/python scripts/unit_economics.py

All dollar inputs are configurable assumptions, not quoted vendor prices.
Change ASSUMPTIONS and rerun; local-only creators cost the operator no
marginal inference because their compute stays on their own machine.
"""
from __future__ import annotations

import json

ASSUMPTIONS = {
    "active_rate": 0.20,          # monthly active / total installed
    "runs_per_active_day": 0.5,    # research briefs per active creator per day
    "public_brief_cache_hit": 0.60,  # shared public research reused across creators
    "cloud_inference_share": 0.05, # opt-in managed scripts; local stays free
    "cost_per_cloud_brief_usd": 0.15,   # ASSUMPTION: model+queue, adjust
    "storage_gb_per_user": 0.05,        # metadata/preferences, not footage
    "storage_usd_per_gb_month": 0.02,   # ASSUMPTION
    "bandwidth_gb_per_active_month": 0.5,
    "bandwidth_usd_per_gb": 0.08,       # ASSUMPTION
    "support_usd_per_active_month": 0.10,
    "payment_fee_pct": 0.05,            # if a merchant of record is used
}

USER_TIERS = (100, 1_000, 10_000, 100_000, 1_000_000)


def scenario(users: int, a: dict) -> dict:
    active = users * a["active_rate"]
    briefs_month = active * a["runs_per_active_day"] * 30
    shared = briefs_month * a["public_brief_cache_hit"]
    unique_briefs = briefs_month - shared
    cloud_briefs = briefs_month * a["cloud_inference_share"]
    storage_gb = users * a["storage_gb_per_user"]
    bandwidth_gb = active * a["bandwidth_gb_per_active_month"]
    inference_cost = cloud_briefs * a["cost_per_cloud_brief_usd"]
    storage_cost = storage_gb * a["storage_usd_per_gb_month"]
    bandwidth_cost = bandwidth_gb * a["bandwidth_usd_per_gb"]
    support_cost = active * a["support_usd_per_active_month"]
    total = inference_cost + storage_cost + bandwidth_cost + support_cost
    return {
        "users": users,
        "active": round(active),
        "briefs_month": round(briefs_month),
        "unique_briefs_month": round(unique_briefs),
        "inference_cost_usd": round(inference_cost, 2),
        "storage_cost_usd": round(storage_cost, 2),
        "bandwidth_cost_usd": round(bandwidth_cost, 2),
        "support_cost_usd": round(support_cost, 2),
        "total_month_usd": round(total, 2),
        "cost_per_active_usd": round(total / active, 3) if active else 0,
        "zero_margin_arpu_usd": round(total / active, 3) if active else 0,
    }


def main() -> None:
    out = {"assumptions": ASSUMPTIONS, "scenarios": [
        scenario(users, ASSUMPTIONS) for users in USER_TIERS
    ]}
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
