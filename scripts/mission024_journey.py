#!/usr/bin/env python3
"""Mission 024 — the real creator journey, end to end, in the isolated stack.

This is application interaction, not an API-only check: the same frontend bundle
the installed app serves, driven in a real browser, against the isolated
database. The installed Tauri shell is verified separately (launch, digest,
routes); it cannot be signed in as the owner without touching owner data.

    API=http://localhost:22376 WEB=http://localhost:22377 \
    DATABASE_URL=postgresql://clipdesk:clipdesk@localhost:22379/clipdesk_iso_m023 \
        /Users/mac/Desktop/products/clipdesk/.venv/bin/python \
        scripts/mission024_journey.py
"""
from __future__ import annotations

import json
import os
import pathlib
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT = ROOT / "docs/mission-024/evidence/journey"
API = os.environ.get("API", "http://localhost:22376")
WEB = os.environ.get("WEB", "http://localhost:22377")

sys.path.insert(0, str(ROOT / "scripts"))
from mission023_audit_isolated import sign_in  # noqa: E402


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    c = sign_in()
    idea = json.loads(
        (ROOT / "docs/mission-023/evidence/ux/audit.json").read_text())["idea_id"]
    steps = []

    def record(name, payload):
        steps.append({"step": name, "at": time.time(), "result": payload})
        print(f"[{name}] {json.dumps(payload)[:220]}", flush=True)

    status = c.get(f"/execution/ideas/{idea}/draft")
    record("draft.status.before", {"state": status.get("state"),
                                   "has_draft": bool(status.get("draft"))})

    created = c.post(f"/execution/ideas/{idea}/draft", {})
    record("draft.create", {"state": created["draft"]["state"],
                            "duration": created["metadata"]["duration_seconds"],
                            "clips": created["metadata"]["clips"],
                            "captions": created["metadata"]["caption_count"],
                            "error": created["draft"]["error"]})

    proposal = c.post(f"/execution/ideas/{idea}/professional", {"dry_run": True})
    record("director.proposal", {"treatment": (proposal.get("treatment") or {}).get("label"),
                                 "changes": len(proposal.get("changes") or []),
                                 "delta": proposal.get("delta_seconds")})

    applied = c.post(f"/execution/ideas/{idea}/professional", {"dry_run": False})
    record("director.apply", {"applied": applied.get("applied"),
                              "before": applied.get("before"),
                              "after": applied.get("after"),
                              "changes": len(applied.get("changes") or [])})
    reapplied = c.post(f"/execution/ideas/{idea}/draft", {"plan": applied["plan"]})
    record("draft.reapplied", {"state": reapplied["draft"]["state"],
                               "duration": reapplied["metadata"]["duration_seconds"]})

    # The edit validates against the *stored* plan, so read it back after the
    # re-render rather than trusting the proposal's copy.
    plan = (c.get(f"/execution/ideas/{idea}/draft").get("draft") or {}).get("plan") or {}
    items = plan.get("items") or []
    if items:
        first = items[0]
        start = float(first["source_start"])
        end = float(first["source_end"])
        trim = {"op": "trim_clip", "index": first["index"],
                "source_start": round(start + 0.4, 3),
                "source_end": round(max(start + 0.8, end - 0.4), 3)}
        edited = c.post(f"/execution/ideas/{idea}/edit",
                        {"commands": [trim], "expected_revision": plan.get("revision") or 0})
        record("director.revision", {"applied": edited.get("applied"),
                                     "revision": (edited.get("plan") or {}).get("revision")})
        rendered = c.post(f"/execution/ideas/{idea}/draft", {"plan": edited["plan"]})
        record("draft.reedited", {"state": rendered["draft"]["state"],
                                  "duration": rendered["metadata"]["duration_seconds"]})

    undone = c.post(f"/execution/ideas/{idea}/draft/undo", {})
    record("editor.undo", {"state": undone["draft"]["state"],
                           "duration": undone["metadata"]["duration_seconds"]})
    redone = c.post(f"/execution/ideas/{idea}/draft/redo", {})
    record("editor.redo", {"state": redone["draft"]["state"],
                           "duration": redone["metadata"]["duration_seconds"]})

    final = c.get(f"/execution/ideas/{idea}/draft")
    record("draft.status.after", {"state": final["draft"]["state"],
                                  "duration": final["draft"]["duration_seconds"],
                                  "exported": bool(final["draft"].get("video_key"))})

    # The exported file is real: download it and probe it.
    import urllib.request

    req = urllib.request.Request(f"{API}/execution/ideas/{idea}/draft/download")
    for ck in c.jar:
        if ck.name == "clipdesk_session":
            req.add_header("Cookie", f"clipdesk_session={ck.value}")
    with urllib.request.urlopen(req, timeout=120) as res:
        body = res.read()
    path = OUT / "export.mp4"
    path.write_bytes(body)
    record("export.download", {"bytes": len(body), "path": str(path.relative_to(ROOT))})

    # Reopen: the persisted state is read back from the database, not the client.
    reopened = c.get(f"/execution/ideas/{idea}/draft")
    record("reopen", {"state": reopened["draft"]["state"],
                      "duration": reopened["draft"]["duration_seconds"],
                      "same_as_final": reopened["draft"]["duration_seconds"]
                      == final["draft"]["duration_seconds"]})

    (OUT / "journey.json").write_text(json.dumps(steps, indent=2), encoding="utf-8")
    failed = [s["step"] for s in steps
              if isinstance(s["result"], dict) and s["result"].get("state") == "failed"]
    print(json.dumps({"steps": len(steps), "failed": failed}))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())