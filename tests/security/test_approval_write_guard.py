"""No script may write a creator approval by direct SQL.

On 2026-12-07 the official-channel campaign approved three flagship videos by
direct SQL as the owner (``scripts/campaign/07_approve.py``). That is not a
creator approval: only an explicit, authenticated creator action through the
product may mark a video approved. Scripts may prepare content, but they must
never set the approval columns themselves.
"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"

# One SQL statement, then any write to an approval column.
_STATEMENT = re.compile(r"UPDATE\s+video_ideas\b(?P<body>[^;]*);", re.IGNORECASE | re.DOTALL)
_APPROVAL_COLUMN = re.compile(
    r"(status\s*=\s*['\"]approved['\"]|approved_version\s*=|approval_fingerprint\s*=)",
    re.IGNORECASE,
)


def test_no_script_writes_approval_state_by_sql() -> None:
    offenders: list[str] = []
    for path in sorted(SCRIPTS.rglob("*.py")):
        text = path.read_text(encoding="utf-8", errors="replace")
        for match in _STATEMENT.finditer(text):
            if _APPROVAL_COLUMN.search(match.group("body")):
                offenders.append(str(path.relative_to(ROOT)))
                break
    assert not offenders, (
        "scripts must not write a creator approval by direct SQL; use the "
        f"authenticated product surface instead: {offenders}"
    )
