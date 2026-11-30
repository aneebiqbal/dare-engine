#!/usr/bin/env python3
"""Clipdesk unit economics model (Cycle 7, PROVISIONAL).

Reproducible CLI cost model for a local-first creator-intelligence product.
It separates three cost pools:

  * LOCAL COMPUTE COST      - paid by the creator on their own machine.
  * CLIPDESK CLOUD COST     - paid by the operator (hosting, cloud inference,
                              shared research cache serving, monitoring, support).
  * THIRD-PARTY PROVIDER    - paid to outside providers (payment processing,
                              external API requests).

Nothing here is a live invoice. Every infrastructure number is an explicit,
overridable assumption. The payment fee defaults to Stripe's published US
standard card rate; inference and hosting numbers are labelled placeholders.

Sources (checked 2026-11-29):
  * Stripe US standard card rate 2.9% + $0.30 per successful charge:
    https://stripe.com/pricing and
    https://support.stripe.com/questions/manually-entered-card-payments
  * Paddle Checkout rate 5% + $0.50 per transaction (merchant of record):
    https://www.paddle.com/pricing
  * Lemon Squeezy is winding down (no new sign-ups 2026-11-16, stops processing
    2027-03-31): https://docs.lemonsqueezy.com/migration

Usage:
  python scripts/unit_economics.py --scale 1000
  python scripts/unit_economics.py --scale 1M --json
  python scripts/unit_economics.py --scenarios
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from dataclasses import dataclass, asdict
from typing import Any

PAYMENT_FEE_SOURCE = (
    "Stripe published US standard card rate 2.9% + $0.30 per successful "
    "charge (stripe.com/pricing; support.stripe.com/questions/"
    "manually-entered-card-payments, checked 2026-11-29). Paddle's published "
    "Checkout rate is 5% + $0.50 (paddle.com/pricing). Placeholder: replace "
    "with the signed provider's quote."
)

# PROVISIONAL placeholders - NOT verified provider prices.
INFERENCE_PRICE_SOURCE = (
    "PROVISIONAL placeholder ($0.30/M input, $1.50/M output). Not a live "
    "quote. Replace with the inference provider's official list price."
)
HOSTING_PRICE_SOURCE = (
    "PROVISIONAL placeholder for DB/storage/bandwidth/research-serving rates. "
    "Not a live quote. Replace with the host's actual invoice rates."
)

DAYS_PER_MONTH = 30.0
MINUTES_PER_MONTH = DAYS_PER_MONTH * 24.0 * 60.0


@dataclass
class Assumptions:
    """Every number the model uses. Defaults are deliberately conservative."""

    # --- user scale and activity -------------------------------------------
    scale: int = 1000                       # total registered/local users
    dau_percent: float = 0.10               # daily active users / scale
    active_creator_percent: float = 0.50    # creators who run research / DAU
    research_runs_per_creator: float = 4.0  # completed research runs / creator / month
    cache_hit_rate: float = 0.60            # shared research cache hit rate
    connected_channels: float = 1.0         # channels per research run (API fan-out)

    # --- cloud inference (opt-in) ------------------------------------------
    cloud_creator_percent: float = 0.10     # creators who use cloud scripts
    cloud_scripts_per_brief: float = 1.0
    cloud_script_minutes: float = 3.0
    cloud_inference_input_tokens_per_script: int = 8000
    cloud_inference_output_tokens_per_script: int = 2000
    cloud_inference_cost_per_mtok_input: float = 0.30   # PROVISIONAL
    cloud_inference_cost_per_mtok_output: float = 1.50  # PROVISIONAL
    max_concurrent_cloud_sessions: int = 8  # explicit capacity bound
    peak_concurrency_factor: float = 8.0    # peak / average session ratio

    # --- operator cloud hosting --------------------------------------------
    research_cost_per_run: float = 0.02     # PROVISIONAL serving cost / cache miss
    db_gb_per_user: float = 0.01
    db_cost_per_gb: float = 0.10            # PROVISIONAL
    storage_gb_per_active_creator: float = 0.20
    storage_cost_per_gb: float = 0.02       # PROVISIONAL
    bandwidth_gb_per_active_creator: float = 1.0
    bandwidth_cost_per_gb: float = 0.09     # PROVISIONAL
    monitoring_fixed_monthly: float = 50.0
    monitoring_per_active_creator: float = 0.005
    support_fixed_monthly: float = 200.0
    support_per_active_creator: float = 0.01

    # --- third-party providers ---------------------------------------------
    external_api_requests_per_research: float = 50.0
    external_api_cost_per_request: float = 0.0  # YouTube Data API is free within quota
    payment_fee_percent: float = 2.9        # documented placeholder, see source
    payment_fee_fixed: float = 0.30

    # --- revenue ------------------------------------------------------------
    arpu_usd_per_active_creator: float = 1.00   # PROVISIONAL blend of paid tiers

    # --- user-borne local compute ------------------------------------------
    local_hours_per_active_creator: float = 20.0
    local_power_kw: float = 0.08
    electricity_usd_per_kwh: float = 0.15

    # --- quota / bottleneck thresholds -------------------------------------
    research_capacity_per_month: int = 100000
    min_cache_hit_rate: float = 0.50
    db_quota_gb: float = 1000.0
    free_research_runs_per_month: int = 30

    def validate(self) -> None:
        for name in ("dau_percent", "active_creator_percent", "cache_hit_rate",
                     "cloud_creator_percent"):
            value = getattr(self, name)
            if value < 0 or value > 1:
                raise ValueError(f"{name} must be between 0 and 1, got {value}")
        if self.scale <= 0:
            raise ValueError("scale must be positive")
        if self.max_concurrent_cloud_sessions < 1:
            raise ValueError("max_concurrent_cloud_sessions must be >= 1")


def parse_scale(text: str) -> int:
    """Accept 1000, 1k, 10k, 100k, 1M (case-insensitive)."""
    raw = str(text).strip().lower()
    multipliers = {"k": 1_000, "m": 1_000_000}
    if raw and raw[-1] in multipliers:
        return int(raw[:-1]) * multipliers[raw[-1]]
    return int(raw)


def build_model(a: Assumptions) -> dict[str, Any]:
    a.validate()

    # --- derived activity ---------------------------------------------------
    dau = a.scale * a.dau_percent
    active_creators = dau * a.active_creator_percent
    research_runs = active_creators * a.research_runs_per_creator
    briefs = research_runs                      # each completed run yields a brief
    cache_misses = research_runs * (1.0 - a.cache_hit_rate)
    cloud_briefs = briefs * a.cloud_creator_percent
    cloud_scripts = cloud_briefs * a.cloud_scripts_per_brief
    cloud_sessions = cloud_scripts

    # Average concurrent sessions, scaled to a peak, then hard-capped by the
    # explicit capacity assumption. Local users never become cloud sessions.
    avg_concurrency = cloud_scripts * a.cloud_script_minutes / MINUTES_PER_MONTH
    uncapped_concurrency = max(1, math.ceil(avg_concurrency * a.peak_concurrency_factor))
    concurrency = min(a.max_concurrent_cloud_sessions, uncapped_concurrency)

    # --- LOCAL COMPUTE COST (user-borne) -----------------------------------
    local_kwh_per_creator = a.local_hours_per_active_creator * a.local_power_kw
    local_cost_per_creator = local_kwh_per_creator * a.electricity_usd_per_kwh
    local_total = local_cost_per_creator * active_creators

    # --- CLIPDESK CLOUD COST (operator) ------------------------------------
    research_serving = cache_misses * a.research_cost_per_run
    cloud_inference = cloud_scripts * (
        a.cloud_inference_input_tokens_per_script / 1e6
        * a.cloud_inference_cost_per_mtok_input
        + a.cloud_inference_output_tokens_per_script / 1e6
        * a.cloud_inference_cost_per_mtok_output
    )
    db_gb = a.scale * a.db_gb_per_user
    db_cost = db_gb * a.db_cost_per_gb
    storage_gb = active_creators * a.storage_gb_per_active_creator
    storage_cost = storage_gb * a.storage_cost_per_gb
    bandwidth_gb = active_creators * a.bandwidth_gb_per_active_creator
    bandwidth_cost = bandwidth_gb * a.bandwidth_cost_per_gb
    monitoring_variable = active_creators * a.monitoring_per_active_creator
    support_variable = active_creators * a.support_per_active_creator
    monitoring = a.monitoring_fixed_monthly + monitoring_variable
    support = a.support_fixed_monthly + support_variable

    cloud_variable = (
        research_serving + cloud_inference + db_cost + storage_cost
        + bandwidth_cost + monitoring_variable + support_variable
    )
    cloud_fixed = a.monitoring_fixed_monthly + a.support_fixed_monthly
    cloud_total = cloud_variable + cloud_fixed

    # --- THIRD-PARTY PROVIDER COST -----------------------------------------
    external_api = (
        cache_misses * a.connected_channels
        * a.external_api_requests_per_research * a.external_api_cost_per_request
    )
    payment_fee_per_creator = (
        a.arpu_usd_per_active_creator * a.payment_fee_percent / 100.0
        + a.payment_fee_fixed
    )
    payment_processing = payment_fee_per_creator * active_creators
    third_party_total = external_api + payment_processing

    operator_total = cloud_total + third_party_total

    # --- metrics ------------------------------------------------------------
    cost_per_active_creator = operator_total / active_creators
    cost_per_brief = operator_total / briefs
    cost_per_cloud_script = cloud_inference / cloud_scripts if cloud_scripts else 0.0
    revenue = a.arpu_usd_per_active_creator * active_creators
    variable_per_creator = cloud_variable / active_creators
    contribution_margin = (
        a.arpu_usd_per_active_creator - variable_per_creator - payment_fee_per_creator
    )
    break_even_active = (
        cloud_fixed / contribution_margin if contribution_margin > 0 else None
    )
    active_per_user = a.dau_percent * a.active_creator_percent
    break_even_users = break_even_active / active_per_user if break_even_active else None

    # --- quota bottlenecks --------------------------------------------------
    bottlenecks: list[dict[str, Any]] = []
    if research_runs > a.research_capacity_per_month:
        bottlenecks.append({
            "quota": "research_runs_per_month",
            "demand": round(research_runs, 1),
            "capacity": a.research_capacity_per_month,
            "note": "research demand exceeds provisioned monthly capacity",
        })
    if a.cache_hit_rate < a.min_cache_hit_rate:
        bottlenecks.append({
            "quota": "shared_research_cache_hit_rate",
            "value": a.cache_hit_rate,
            "minimum": a.min_cache_hit_rate,
            "note": "cache hit rate below target; every miss costs a cloud run",
        })
    if concurrency >= a.max_concurrent_cloud_sessions:
        bottlenecks.append({
            "quota": "cloud_inference_concurrency",
            "value": concurrency,
            "capacity": a.max_concurrent_cloud_sessions,
            "uncapped": uncapped_concurrency,
            "note": "cloud inference concurrency is capped; excess demand queues",
        })
    if db_gb > a.db_quota_gb:
        bottlenecks.append({
            "quota": "database_size_gb",
            "value": round(db_gb, 1),
            "capacity": a.db_quota_gb,
            "note": "database size exceeds quota",
        })
    if a.research_runs_per_creator > a.free_research_runs_per_month:
        bottlenecks.append({
            "quota": "free_research_runs_per_month",
            "value": a.research_runs_per_creator,
            "free_allowance": a.free_research_runs_per_month,
            "note": "creator usage exceeds the free allowance; paid tier required",
        })

    return {
        "assumptions": asdict(a),
        "sources": {
            "payment_fee": PAYMENT_FEE_SOURCE,
            "cloud_inference_price": INFERENCE_PRICE_SOURCE,
            "hosting_price": HOSTING_PRICE_SOURCE,
        },
        "derived": {
            "dau": round(dau, 2),
            "active_creators": round(active_creators, 2),
            "research_runs": round(research_runs, 2),
            "completed_briefs": round(briefs, 2),
            "cache_misses": round(cache_misses, 2),
            "cloud_briefs": round(cloud_briefs, 2),
            "cloud_scripts": round(cloud_scripts, 2),
            "cloud_inference_sessions": round(cloud_sessions, 2),
            "avg_concurrency": round(avg_concurrency, 4),
            "uncapped_peak_concurrency": uncapped_concurrency,
            "cloud_inference_concurrent_sessions": concurrency,
        },
        "costs": {
            "local_compute": {
                "borne_by": "user",
                "per_active_creator_usd": round(local_cost_per_creator, 4),
                "total_usd": round(local_total, 2),
                "detail": {
                    "kwh_per_active_creator": round(local_kwh_per_creator, 2),
                    "electricity_usd_per_kwh": a.electricity_usd_per_kwh,
                },
            },
            "clipdesk_cloud": {
                "total_usd": round(cloud_total, 2),
                "fixed_usd": round(cloud_fixed, 2),
                "variable_usd": round(cloud_variable, 2),
                "breakdown": {
                    "research_serving": round(research_serving, 2),
                    "cloud_inference": round(cloud_inference, 2),
                    "database": round(db_cost, 2),
                    "storage": round(storage_cost, 2),
                    "bandwidth": round(bandwidth_cost, 2),
                    "monitoring": round(monitoring, 2),
                    "support": round(support, 2),
                },
            },
            "third_party_provider": {
                "total_usd": round(third_party_total, 2),
                "breakdown": {
                    "external_api_requests": round(external_api, 2),
                    "payment_processing": round(payment_processing, 2),
                },
            },
            "operator_total_usd": round(operator_total, 2),
            "user_borne_total_usd": round(local_total, 2),
        },
        "metrics": {
            "cost_per_active_creator_usd": round(cost_per_active_creator, 4),
            "cost_per_completed_brief_usd": round(cost_per_brief, 4),
            "cost_per_cloud_script_usd": round(cost_per_cloud_script, 6),
            "revenue_usd": round(revenue, 2),
            "contribution_margin_per_active_creator_usd": round(contribution_margin, 4),
            "contribution_margin_percent": round(
                100.0 * contribution_margin / a.arpu_usd_per_active_creator, 2
            ),
            "fixed_cost_monthly_usd": round(cloud_fixed, 2),
            "variable_cost_per_active_creator_usd": round(variable_per_creator, 4),
            "payment_fee_per_active_creator_usd": round(payment_fee_per_creator, 4),
            "break_even_active_creators": (
                round(break_even_active, 1) if break_even_active else None
            ),
            "break_even_total_users": round(break_even_users, 0) if break_even_users else None,
        },
        "quota_bottlenecks": bottlenecks,
    }


def _fmt(value: Any) -> str:
    if value is None:
        return "n/a (negative contribution margin)"
    if isinstance(value, float):
        return f"{value:,.4f}"
    return f"{value:,}"


def render_text(result: dict[str, Any]) -> str:
    d = result["derived"]
    c = result["costs"]
    m = result["metrics"]
    a = result["assumptions"]
    lines = [
        f"Clipdesk unit economics - scale {a['scale']:,} users (PROVISIONAL)",
        "",
        "Derived activity",
        f"  DAU {d['dau']:,.0f} | active creators {d['active_creators']:,.0f} | "
        f"research runs {d['research_runs']:,.0f} | completed briefs {d['completed_briefs']:,.0f}",
        f"  cache misses {d['cache_misses']:,.0f} | cloud scripts {d['cloud_scripts']:,.0f} | "
        f"cloud concurrency {d['cloud_inference_concurrent_sessions']} "
        f"(uncapped peak {d['uncapped_peak_concurrency']}, cap {a['max_concurrent_cloud_sessions']})",
        "",
        "LOCAL COMPUTE COST (paid by the user, not the operator)",
        f"  {_fmt(c['local_compute']['total_usd'])} USD/mo total | "
        f"{_fmt(c['local_compute']['per_active_creator_usd'])} USD per active creator",
        "",
        "CLIPDESK CLOUD COST (operator)",
        f"  {_fmt(c['clipdesk_cloud']['total_usd'])} USD/mo | "
        f"fixed {_fmt(c['clipdesk_cloud']['fixed_usd'])} | variable {_fmt(c['clipdesk_cloud']['variable_usd'])}",
    ]
    for key, value in c["clipdesk_cloud"]["breakdown"].items():
        lines.append(f"    {key:<20} {_fmt(value)}")
    lines += [
        "",
        "THIRD-PARTY PROVIDER COST (operator)",
        f"  {_fmt(c['third_party_provider']['total_usd'])} USD/mo",
    ]
    for key, value in c["third_party_provider"]["breakdown"].items():
        lines.append(f"    {key:<20} {_fmt(value)}")
    lines += [
        "",
        "Metrics",
        f"  operator total            {_fmt(c['operator_total_usd'])} USD/mo",
        f"  cost per active creator    {_fmt(m['cost_per_active_creator_usd'])} USD/mo",
        f"  cost per completed brief   {_fmt(m['cost_per_completed_brief_usd'])} USD",
        f"  cost per cloud script      {_fmt(m['cost_per_cloud_script_usd'])} USD",
        f"  revenue                    {_fmt(m['revenue_usd'])} USD/mo",
        f"  contribution margin        {_fmt(m['contribution_margin_per_active_creator_usd'])} "
        f"USD/creator ({m['contribution_margin_percent']}%)",
        f"  break-even active creators {m['break_even_active_creators']}",
        f"  break-even total users     {m['break_even_total_users']}",
        "",
        "Quota bottlenecks",
    ]
    if result["quota_bottlenecks"]:
        for b in result["quota_bottlenecks"]:
            lines.append(f"  - {b['quota']}: {b['note']}")
    else:
        lines.append("  none at this scale")
    return "\n".join(lines)


def _add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--scale", type=parse_scale, default=1000,
                        help="registered users: 100 | 1k | 10k | 100k | 1M")
    parser.add_argument("--scenarios", action="store_true",
                        help="run the default 100/1k/10k/100k/1M scenarios")
    parser.add_argument("--json", action="store_true", help="emit JSON")
    parser.add_argument("--dau-percent", type=float, default=Assumptions.dau_percent)
    parser.add_argument("--active-creator-percent", type=float,
                        default=Assumptions.active_creator_percent)
    parser.add_argument("--research-runs-per-creator", type=float,
                        default=Assumptions.research_runs_per_creator)
    parser.add_argument("--cache-hit-rate", type=float, default=Assumptions.cache_hit_rate)
    parser.add_argument("--connected-channels", type=float,
                        default=Assumptions.connected_channels)
    parser.add_argument("--cloud-creator-percent", type=float,
                        default=Assumptions.cloud_creator_percent)
    parser.add_argument("--cloud-scripts-per-brief", type=float,
                        default=Assumptions.cloud_scripts_per_brief)
    parser.add_argument("--cloud-script-minutes", type=float,
                        default=Assumptions.cloud_script_minutes)
    parser.add_argument("--cloud-inference-input-tokens", type=int,
                        default=Assumptions.cloud_inference_input_tokens_per_script)
    parser.add_argument("--cloud-inference-output-tokens", type=int,
                        default=Assumptions.cloud_inference_output_tokens_per_script)
    parser.add_argument("--cloud-inference-cost-per-mtok-input", type=float,
                        default=Assumptions.cloud_inference_cost_per_mtok_input)
    parser.add_argument("--cloud-inference-cost-per-mtok-output", type=float,
                        default=Assumptions.cloud_inference_cost_per_mtok_output)
    parser.add_argument("--max-concurrent-cloud-sessions", type=int,
                        default=Assumptions.max_concurrent_cloud_sessions)
    parser.add_argument("--peak-concurrency-factor", type=float,
                        default=Assumptions.peak_concurrency_factor)
    parser.add_argument("--research-cost-per-run", type=float,
                        default=Assumptions.research_cost_per_run)
    parser.add_argument("--db-gb-per-user", type=float, default=Assumptions.db_gb_per_user)
    parser.add_argument("--db-cost-per-gb", type=float, default=Assumptions.db_cost_per_gb)
    parser.add_argument("--storage-gb-per-active-creator", type=float,
                        default=Assumptions.storage_gb_per_active_creator)
    parser.add_argument("--storage-cost-per-gb", type=float,
                        default=Assumptions.storage_cost_per_gb)
    parser.add_argument("--bandwidth-gb-per-active-creator", type=float,
                        default=Assumptions.bandwidth_gb_per_active_creator)
    parser.add_argument("--bandwidth-cost-per-gb", type=float,
                        default=Assumptions.bandwidth_cost_per_gb)
    parser.add_argument("--monitoring-fixed-monthly", type=float,
                        default=Assumptions.monitoring_fixed_monthly)
    parser.add_argument("--support-fixed-monthly", type=float,
                        default=Assumptions.support_fixed_monthly)
    parser.add_argument("--external-api-cost-per-request", type=float,
                        default=Assumptions.external_api_cost_per_request)
    parser.add_argument("--payment-fee-percent", type=float,
                        default=Assumptions.payment_fee_percent)
    parser.add_argument("--payment-fee-fixed", type=float,
                        default=Assumptions.payment_fee_fixed)
    parser.add_argument("--arpu-usd-per-active-creator", type=float,
                        default=Assumptions.arpu_usd_per_active_creator)
    parser.add_argument("--local-hours-per-active-creator", type=float,
                        default=Assumptions.local_hours_per_active_creator)
    parser.add_argument("--local-power-kw", type=float, default=Assumptions.local_power_kw)
    parser.add_argument("--electricity-usd-per-kwh", type=float,
                        default=Assumptions.electricity_usd_per_kwh)
    parser.add_argument("--research-capacity-per-month", type=int,
                        default=Assumptions.research_capacity_per_month)
    parser.add_argument("--min-cache-hit-rate", type=float,
                        default=Assumptions.min_cache_hit_rate)
    parser.add_argument("--db-quota-gb", type=float, default=Assumptions.db_quota_gb)


def _assumptions_from_args(args: argparse.Namespace) -> Assumptions:
    fields = {f for f in Assumptions.__dataclass_fields__}
    return Assumptions(**{k: v for k, v in vars(args).items() if k in fields})


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    _add_arguments(parser)
    args = parser.parse_args(argv)

    if args.scenarios:
        if args.json:
            print(json.dumps([build_model(Assumptions(scale=s))
                              for s in (100, 1_000, 10_000, 100_000, 1_000_000)],
                             indent=2))
            return 0
        for scale in (100, 1_000, 10_000, 100_000, 1_000_000):
            result = build_model(Assumptions(scale=scale))
            print(render_text(result))
            print()
        return 0

    result = build_model(_assumptions_from_args(args))
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print(render_text(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
