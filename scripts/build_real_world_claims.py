"""Build the held-out real-world claim evaluation collection.

Synthetic pairs (``dataset.json``) prove the classifier's mechanics. This is the
honest real-world half: every item names a real public source that was actually
fetched for this mission (URL, title, publication date) and quotes the source
text it rests on, across the categories the mandate names — technical product
claims, current releases, statistics, comparisons, temporal statements,
predictions, opinions, partial support, conflicting sources, unsupported
extrapolation and multilingual numbers in Urdu and English.

No human has certified these labels. Every item is therefore
``label = "pending_human_review"`` and is **excluded from accuracy**, exactly
like the older live-run queue. ``heuristic_status`` is what
``claims.review_sentence`` makes of the quoted evidence; it is triage only,
never human-certified ground truth, and never used to tune the classifier. The
first half is the development slice (a human may review and correct it); the
second half is held out and must not be tuned against.

    .venv/bin/python scripts/build_real_world_claims.py
"""
from __future__ import annotations

import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT = ROOT / "fixtures" / "claim_eval" / "real_world_v1.json"

PG18 = {
    "id": "pg18",
    "title": "PostgreSQL 18 Release Notes",
    "url": "https://www.postgresql.org/docs/18/release-18.html",
    "published_at": "2025-09-25",
    "quote": (
        "Release date: 2025-09-25. PostgreSQL 18 contains many new features and "
        "enhancements, including: An asynchronous I/O (AIO) subsystem that can "
        "improve performance of sequential scans, bitmap heap scans, vacuums, and "
        "other operations. pg_upgrade now retains optimizer statistics. uuidv7() "
        "function for generating timestamp-ordered UUIDs. OAuth authentication "
        "support. Increase server variables effective_io_concurrency's and "
        "maintenance_io_concurrency's default values to 16."
    ),
}
PY314 = {
    "id": "py314",
    "title": "Python 3.14.0 release",
    "url": "https://www.python.org/downloads/release/python-3140/",
    "published_at": "2025-10-07",
    "quote": (
        "Release date: Oct. 7, 2025. This is the stable release of Python 3.14.0. "
        "Note: Python 3.14.0 has been superseded by Python 3.14.11. Major new "
        "features of the 3.14 series, compared to 3.13: PEP 779: Free-threaded "
        "Python is officially supported. PEP 750: Template string literals "
        "(t-strings) for custom string processing. PEP 734: Multiple interpreters "
        "in the stdlib. PEP 784: A new module compression.zstd."
    ),
}
FFMPEG = {
    "id": "ffmpeg",
    "title": "FFmpeg License and Legal Considerations",
    "url": "https://www.ffmpeg.org/legal.html",
    "published_at": None,
    "quote": (
        "FFmpeg is licensed under the GNU Lesser General Public License (LGPL) "
        "version 2.1 or later. However, FFmpeg incorporates several optional parts "
        "and optimizations that are covered by the GNU General Public License (GPL) "
        "version 2 or later. If those parts get used the GPL applies to all of "
        "FFmpeg. Note that FFmpeg is not available under any other licensing terms, "
        "especially not proprietary/commercial ones, not even in exchange for payment."
    ),
}
SOURCES = {"pg18": PG18, "py314": PY314, "ffmpeg": FFMPEG}

# (category, claim, source_id)
ITEMS = [
    ("technical_product_claim",
     "PostgreSQL 18 adds an asynchronous I/O subsystem.", "pg18"),
    ("technical_product_claim",
     "PostgreSQL 18 removes OAuth authentication support.", "pg18"),
    ("current_release",
     "PostgreSQL 18 was released on 25 September 2025.", "pg18"),
    ("temporal",
     "PostgreSQL 18 was released in 2024.", "pg18"),
    ("scope_mismatch",
     "PostgreSQL 18 adds asynchronous I/O and removes every index type.", "pg18"),
    ("unsupported_extrapolation",
     "PostgreSQL 18's asynchronous I/O means every query will be twice as fast.",
     "pg18"),
    ("statistic",
     "PostgreSQL 18 raises the default effective_io_concurrency to 16.", "pg18"),
    ("comparison",
     "pg_upgrade now retains optimizer statistics in PostgreSQL 18.", "pg18"),
    ("prediction",
     "PostgreSQL 19 will remove the asynchronous I/O subsystem.", "pg18"),
    ("opinion",
     "PostgreSQL 18 is the best database release of the year.", "pg18"),
    ("current_release",
     "Python 3.14.0 was released on 7 October 2025.", "py314"),
    ("technical_product_claim",
     "Python 3.14 officially supports free-threaded Python.", "py314"),
    ("technical_product_claim",
     "Python 3.14 removes the uuid module.", "py314"),
    ("temporal",
     "Python 3.14.0 is the newest Python 3.14 release.", "py314"),
    ("partial_support",
     "Python 3.14 adds template string literals and removes annotations.", "py314"),
    ("comparison",
     "Python 3.14 is a major release compared with Python 3.13.", "py314"),
    ("multilingual_number",
     "Python 3.14 میں فری تھریڈڈ پائیتھن سرکاری طور پر Supported ہے۔", "py314"),
    ("multilingual_number",
     "پائیتھن 3.14.0 کو 7 اکتوبر 2025 کو جاری کیا گیا تھا۔", "py314"),
    ("technical_product_claim",
     "FFmpeg is licensed under the LGPL version 2.1 or later.", "ffmpeg"),
    ("technical_product_claim",
     "FFmpeg is available under a proprietary commercial licence.", "ffmpeg"),
    ("partial_support",
     "FFmpeg is entirely GPL-licensed.", "ffmpeg"),
    ("unsupported_extrapolation",
     "FFmpeg's licence means you may never link it into a paid product.", "ffmpeg"),
    ("opinion",
     "FFmpeg is the best multimedia framework available.", "ffmpeg"),
    ("conflicting_sources",
     "FFmpeg is available under proprietary terms for a fee.", "ffmpeg"),
]


def build() -> dict:
    items = []
    half = len(ITEMS) // 2
    for index, (category, claim, sid) in enumerate(ITEMS):
        source = SOURCES[sid]
        items.append({
            "id": f"rw-{index + 1:03d}",
            "category": category,
            "slice": "development" if index < half else "held_out",
            "provenance": "real_world_pending_human_review",
            "claim": claim,
            "source_ids": [sid],
            "evidence": [{
                "id": sid, "title": source["title"], "url": source["url"],
                "published_at": source["published_at"], "summary": source["quote"],
            }],
            "label": "pending_human_review",
            "heuristic_status": None,
        })
    return {
        "version": "real-world-1",
        "generated_by": "scripts/build_real_world_claims.py",
        "policy": {
            "label": "pending_human_review",
            "accuracy": "excluded until a human certifies each label",
            "heuristic_status": "triage only; never reported as human-certified",
            "slices": "development (may be reviewed) and held_out (must not be tuned against)",
        },
        "counts": {"total": len(items), "development": half,
                   "held_out": len(items) - half},
        "sources": list(SOURCES.values()),
        "items": items,
    }


def main() -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(build(), indent=2))
    print(f"wrote {OUT} ({len(build()['items'])} pairs)")


if __name__ == "__main__":
    main()
