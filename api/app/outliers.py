"""Competitor outlier analysis (compliance-aware).

This module answers one question only: *which public videos performed
unexpectedly well or poorly for their age and format?* It never produces CTR,
retention, revenue or any metric YouTube does not expose, and it never compares
a one-day-old upload with a five-year-old one.

Rules, each from a documented policy or statistical constraint:

* **Format segmentation.** Shorts and long-form are scored separately; a Short
  and a 10-minute video are never ranked together.
* **Minimum age.** A video younger than ``min_age_days`` is excluded from the
  rate baseline (its views/day is still climbing).
* **Robust baseline.** The baseline is the median views/day and the spread is
  the median absolute deviation, not a fixed 2.5x threshold. A fixed multiple
  would call every video in a fast-growing channel an outlier.
* **Minimum sample.** Below ``min_samples`` the segment is reported as
  insufficient, not as a ranking.
* **Uncertainty is stated.** Every outlier carries its sample size, age and
  robust z, and the caller is told what the observations cannot support.
"""
from __future__ import annotations

import datetime
import statistics

SHORT_FORM_MAX_SECONDS = 180
MIN_AGE_DAYS = 2
MIN_SAMPLES = 3
ROBUST_Z = 2.5


def _parse_time(value) -> datetime.datetime | None:
    if isinstance(value, datetime.datetime):
        return value if value.tzinfo else value.replace(tzinfo=datetime.timezone.utc)
    if not value:
        return None
    text = str(value).strip().replace("Z", "+00:00").replace(" ", "+00:00") \
        if str(value).endswith("Z") else str(value).strip()
    try:
        parsed = datetime.datetime.fromisoformat(text)
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=datetime.timezone.utc)


def _segment(video: dict) -> str:
    duration = video.get("duration_seconds")
    if isinstance(duration, int) and duration > 0:
        return "short" if duration <= SHORT_FORM_MAX_SECONDS else "long"
    return "unknown"


def _rate(video: dict, age_days: float) -> float:
    views = video.get("views")
    return round(float(views) / age_days, 1) if isinstance(views, int) and age_days > 0 else 0.0


def analyse(videos: list[dict], *, now: datetime.datetime | None = None,
            min_age_days: int = MIN_AGE_DAYS, min_samples: int = MIN_SAMPLES,
            robust_z: float = ROBUST_Z) -> dict:
    """Segment, baseline and flag outliers. Never fabricates a metric."""
    now = now or datetime.datetime.now(datetime.timezone.utc)
    segments: dict[str, list[dict]] = {"short": [], "long": [], "unknown": []}
    for video in videos or []:
        segments[_segment(video)].append(video)

    out: dict = {"generated_at": now.isoformat(), "min_age_days": min_age_days,
                 "min_samples": min_samples, "robust_z": robust_z, "segments": {}}
    for name, items in segments.items():
        if not items:
            continue
        rated = []
        too_young = 0
        for video in items:
            published = _parse_time(video.get("published_at"))
            if published is None:
                continue
            age = (now - published).total_seconds() / 86400
            if age < min_age_days:
                too_young += 1
                continue
            if not isinstance(video.get("views"), int):
                continue
            rated.append({**video, "age_days": round(age, 1),
                          "views_per_day": _rate(video, age)})
        segment = {"sampled": len(rated), "too_young": too_young,
                   "sufficient": len(rated) >= min_samples}
        if not segment["sufficient"]:
            segment["note"] = (f"only {len(rated)} usable video(s); "
                               f"{min_samples} are needed for a baseline")
            out["segments"][name] = segment
            continue
        rates = [r["views_per_day"] for r in rated]
        baseline = round(statistics.median(rates), 1)
        mad = statistics.median(abs(r - baseline) for r in rates)
        spread = round(mad, 1)
        outliers, uncertain = [], []
        for r in rated:
            z = round(0.6745 * (r["views_per_day"] - baseline) / mad, 2) if mad else 0.0
            entry = {"title": r.get("title"), "url": r.get("url"),
                     "views": r.get("views"), "age_days": r["age_days"],
                     "views_per_day": r["views_per_day"], "robust_z": z}
            if z >= robust_z:
                outliers.append(entry)
            elif z <= -robust_z:
                uncertain.append(entry)
        outliers.sort(key=lambda e: -e["robust_z"])
        segment.update({
            "baseline_views_per_day_median": baseline,
            "median_absolute_deviation": spread,
            "outliers": outliers,
            "underperformers": uncertain,
            "note": "views/day is a public count over public age; it is not CTR, "
                    "retention or revenue, and a high rate can reflect one viral "
                    "upload rather than a repeatable pattern",
        })
        out["segments"][name] = segment
    return out
