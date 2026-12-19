#!/usr/bin/env python3
"""Mission 032.2 end-to-end pipeline evidence.

Creates a real idea, imports original footage, runs the real transcription and
moment detection on the paired computer, then builds a plan and exports a
playable draft. Prints the evidence as JSON.

    CLIPDESK_API_URL=http://localhost:21176 \
      python3 docs/mission-032/pipeline_evidence.py --idea "Custom idea" --file footage.mp4
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys
import time
import urllib.error

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "tests" / "acceptance"))
from helpers import dev_sign_in  # noqa: E402

CHUNK = 1 << 20
BOUNDARY = "----clipdesk0322"


def multipart(fields: dict, file_field: str, filename: str, payload: bytes) -> tuple[bytes, str]:
    parts = []
    for name, value in fields.items():
        parts.append(f'--{BOUNDARY}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode())
    parts.append(
        f'--{BOUNDARY}\r\nContent-Disposition: form-data; name="{file_field}"; '
        f'filename="{filename}"\r\nContent-Type: video/mp4\r\n\r\n'.encode()
        + payload + b"\r\n"
    )
    parts.append(f"--{BOUNDARY}--\r\n".encode())
    return b"".join(parts), f"multipart/form-data; boundary={BOUNDARY}"


def upload_recording(client, idea_id: str, path: pathlib.Path, kind: str) -> dict:
    body, ctype = multipart({}, "file", path.name, path.read_bytes())
    return client.call("POST", f"/execution/ideas/{idea_id}/recordings?kind={kind}",
                       raw=body, ctype=ctype)


def wait_job(client, recording_id: str, timeout: float = 300.0) -> dict:
    deadline = time.time() + timeout
    delay = 1.5
    last = None
    while time.time() < deadline:
        detail = client.get(f"/execution/recordings/{recording_id}/understand")
        last = detail
        state = (detail.get("job") or {}).get("state")
        if state in ("done", "failed", None):
            return detail
        time.sleep(delay)
        delay = min(delay * 1.4, 8.0)
    return last


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--idea", required=True)
    ap.add_argument("--file", required=True, type=pathlib.Path)
    ap.add_argument("--brief", default=None)
    ap.add_argument("--plan", default=None, help="JSON file with an explicit plan")
    ap.add_argument("--out", default="docs/mission-032/footage/export.mp4")
    args = ap.parse_args()

    client = dev_sign_in("Alice")
    idea = client.post("/ideas", {"title": args.idea, "brief": args.brief or args.idea})
    idea_id = idea["id"]
    print(json.dumps({"idea_id": idea_id, "title": idea.get("title")}))

    saved = upload_recording(client, idea_id, args.file, "import")
    print(json.dumps({"recording": saved}))
    recording_id = saved["id"]

    client.post(f"/execution/recordings/{recording_id}/understand", {})
    detail = wait_job(client, recording_id)
    print(json.dumps({
        "analysis": detail.get("analysis"),
        "transcript": detail.get("transcript"),
        "moments": detail.get("moments"),
        "job": detail.get("job"),
    }))

    preview = client.get(f"/execution/ideas/{idea_id}/draft")
    plan = preview["plan"]
    print(json.dumps({"basis": plan.get("basis"), "items": len(plan.get("items") or [])}))

    payload = {}
    if args.plan:
        payload["plan"] = json.loads(pathlib.Path(args.plan).read_text())
    rendered = client.post(f"/execution/ideas/{idea_id}/draft", payload)
    draft = rendered.get("draft") or {}
    print(json.dumps({"draft": {k: draft.get(k) for k in ("id", "state", "duration_seconds", "error")},
                      "metadata": rendered.get("metadata")}))
    if draft.get("state") != "ready":
        raise SystemExit("render did not become ready")

    out = pathlib.Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(client.raw_get(f"/execution/ideas/{idea_id}/draft/download"))
    print(json.dumps({"export": str(out), "bytes": out.stat().st_size}))


if __name__ == "__main__":
    try:
        main()
    except urllib.error.HTTPError as exc:
        print("HTTP", exc.code, exc.read().decode()[:800], file=sys.stderr)
        raise
