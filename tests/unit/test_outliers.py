"""Outlier analysis segments by format, ages honestly and states uncertainty."""
from __future__ import annotations

import datetime
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import outliers  # noqa: E402

NOW = datetime.datetime(2026, 12, 5, tzinfo=datetime.timezone.utc)


def _v(title, views, age_days, duration):
    return {"title": title, "views": views, "duration_seconds": duration,
            "published_at": (NOW - datetime.timedelta(days=age_days)).isoformat(),
            "url": f"https://youtu.be/{title}"}


def test_shorts_and_long_form_are_never_compared():
    videos = [
        _v("short hit", 500000, 10, 30),
        _v("short normal", 1000, 10, 30),
        _v("short normal 2", 1200, 10, 30),
        _v("long hit", 900000, 10, 600),
        _v("long normal", 2000, 10, 600),
        _v("long normal 2", 2200, 10, 600),
    ]
    out = outliers.analyse(videos, now=NOW)
    assert set(out["segments"]) == {"short", "long"}
    assert out["segments"]["short"]["outliers"][0]["title"] == "short hit"
    assert out["segments"]["long"]["outliers"][0]["title"] == "long hit"


def test_a_brand_new_video_is_excluded_from_the_baseline():
    videos = [_v("new", 999999, 1, 600),
              _v("a", 1000, 10, 600), _v("b", 1200, 10, 600)]
    out = outliers.analyse(videos, now=NOW, min_age_days=2)
    assert out["segments"]["long"]["too_young"] == 1
    assert out["segments"]["long"]["sampled"] == 2
    assert out["segments"]["long"]["sufficient"] is False


def test_insufficient_sample_is_reported_not_ranked():
    videos = [_v("a", 100, 10, 600), _v("b", 200, 10, 600)]
    out = outliers.analyse(videos, now=NOW, min_samples=3)
    seg = out["segments"]["long"]
    assert seg["sufficient"] is False
    assert "note" in seg
    assert "outliers" not in seg


def test_robust_z_detects_a_single_viral_upload():
    videos = [_v(f"v{i}", 1000 + i, 10, 600) for i in range(5)]
    videos.append(_v("viral", 100000, 10, 600))
    out = outliers.analyse(videos, now=NOW)
    assert out["segments"]["long"]["outliers"][0]["title"] == "viral"
    assert out["segments"]["long"]["outliers"][0]["robust_z"] > 2.5


def test_no_ctr_retention_or_revenue_is_ever_produced():
    videos = [_v("a", 1000, 10, 600), _v("b", 1200, 10, 600), _v("c", 1300, 10, 600)]
    out = outliers.analyse(videos, now=NOW)

    def keys(obj):
        if isinstance(obj, dict):
            for key, value in obj.items():
                yield key
                yield from keys(value)
        elif isinstance(obj, list):
            for value in obj:
                yield from keys(value)

    assert not (set(keys(out)) & {"ctr", "retention", "revenue", "watch_time",
                                  "subscribers"})
    assert "views/day" in out["segments"]["long"]["note"]
