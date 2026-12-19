#!/usr/bin/env python3
"""Produce the three Mission 032.2 export videos with distinct treatments."""
from __future__ import annotations

import json
import pathlib
import sys
import time
import urllib.error

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "tests" / "acceptance"))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from helpers import dev_sign_in  # noqa: E402
from pipeline_evidence import upload_recording, wait_job  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parents[2]
FOOTAGE = ROOT / "docs" / "mission-032" / "footage"


def new_idea(client, title: str) -> str:
    return client.post("/ideas", {"title": title, "brief": title})["id"]


def render(client, idea_id: str, plan: dict | None = None) -> dict:
    payload = {"plan": plan} if plan else {}
    return client.post(f"/execution/ideas/{idea_id}/draft", payload)


def download(client, idea_id: str, out: pathlib.Path) -> int:
    out.parent.mkdir(parents=True, exist_ok=True)
    data = client.raw_get(f"/execution/ideas/{idea_id}/draft/download")
    out.write_bytes(data)
    return len(data)


def main() -> None:
    client = dev_sign_in("Alice")
    results = {}

    # --- A: Director professional proposal (AI-assisted creative treatment) ---
    idea_a = new_idea(client, "Mission 032.2 A · a tiny machine that sorts light")
    up = upload_recording(client, idea_a, FOOTAGE / "m032_a_invention.mp4", "import")
    detail = wait_job(client, up["id"])
    proposal = client.post(f"/execution/ideas/{idea_a}/professional", {"dry_run": False})
    plan = proposal["plan"]
    rendered = render(client, idea_a, plan)
    out_a = FOOTAGE / "export_A_director.mp4"
    results["A"] = {
        "idea_id": idea_a, "recording": up["id"],
        "treatment": proposal.get("treatment", {}).get("label"),
        "story_beats": len((proposal.get("story") or {}).get("beats") or []),
        "applied_commands": proposal.get("applied"),
        "draft_state": (rendered.get("draft") or {}).get("state"),
        "metadata": rendered.get("metadata"),
        "bytes": download(client, idea_a, out_a),
        "transcript_words": len(detail.get("transcript") or []),
    }

    # --- B: deterministic manual edit (split, reorder, trim, captions) ---
    idea_b = new_idea(client, "Mission 032.2 B · two editors, one clip")
    up = upload_recording(client, idea_b, FOOTAGE / "m032_b_comparison.mp4", "import")
    wait_job(client, up["id"])
    base = client.get(f"/execution/ideas/{idea_b}/draft")["plan"]
    revision = base.get("revision") or 0
    commands = [
        {"op": "split_clip", "index": 1, "at": 3.2},
        {"op": "reorder_clips", "order": [2, 1]},
        {"op": "trim_clip", "index": 2, "source_start": 0.4, "source_end": 3.2},
        {"op": "set_caption", "index": 1, "caption": "Every frame kept."},
        {"op": "set_caption", "index": 2, "caption": "Dead time cut."},
    ]
    edited = client.post(f"/execution/ideas/{idea_b}/edit",
                         {"commands": commands, "expected_revision": revision})
    plan_b = edited.get("plan") or edited
    rendered = render(client, idea_b, plan_b)
    out_b = FOOTAGE / "export_B_manual.mp4"
    results["B"] = {
        "idea_id": idea_b, "recording": up["id"], "treatment": "manual split/reorder/trim",
        "draft_state": (rendered.get("draft") or {}).get("state"),
        "metadata": rendered.get("metadata"),
        "bytes": download(client, idea_b, out_b),
    }

    # --- C: spontaneous take, baseline plan, manual captions + vertical style ---
    idea_c = new_idea(client, "Mission 032.2 C · one take, no script")
    up = upload_recording(client, idea_c, FOOTAGE / "m032_c_spontaneous.mp4", "import")
    wait_job(client, up["id"])
    base = client.get(f"/execution/ideas/{idea_c}/draft")["plan"]
    plan_c = json.loads(json.dumps(base))
    for item in plan_c["items"]:
        item["caption"] = "One take. No script."
    plan_c["style"] = {"aspect": "9:16", "padding": 0.09, "cornerRadius": 18}
    rendered = render(client, idea_c, plan_c)
    out_c = FOOTAGE / "export_C_spontaneous.mp4"
    results["C"] = {
        "idea_id": idea_c, "recording": up["id"],
        "treatment": "baseline whole take + manual captions + vertical style",
        "draft_state": (rendered.get("draft") or {}).get("state"),
        "metadata": rendered.get("metadata"),
        "bytes": download(client, idea_c, out_c),
    }

    print(json.dumps(results, indent=1, default=str))


if __name__ == "__main__":
    try:
        main()
    except urllib.error.HTTPError as exc:
        print("HTTP", exc.code, exc.read().decode()[:1200], file=sys.stderr)
        raise
