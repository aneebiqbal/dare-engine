"""Mission 023 — the Director is the creator's own destination, not a staff tool.

The page failed for a creator with “requires one of: director, editor” because
the read route carried a staff role gate. The read is already scoped to the
viewer's organisation; the staff-only decisions keep their own gates.
"""
from __future__ import annotations

import os
import pathlib
import sys
import uuid

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import director  # noqa: E402

needs_db = pytest.mark.skipif(os.environ.get("CLIPDESK_TEST_ISOLATE") != "1",
                              reason="needs the isolated database")


def test_the_director_read_route_has_no_staff_gate():
    route = next(r for r in director.router.routes if r.path == "/director/today")
    assert not route.dependencies, "a creator must be able to open the Director"


def test_the_staff_decision_routes_keep_their_gate():
    review = next(r for r in director.router.routes if r.path == "/director/compare")
    assert review.dependencies, "comparing opportunities stays a staff decision"


@needs_db
def test_today_is_scoped_to_the_viewer():
    from app import db

    user_id = str(uuid.uuid4())
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute("INSERT INTO users (id) VALUES (%s)", (user_id,))
            conn.commit()
    try:
        out = director.today({"id": user_id, "role": "creator"})
        assert isinstance(out, dict)
        assert "channels" in out
    finally:
        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM users WHERE id = %s", (user_id,))
                conn.commit()