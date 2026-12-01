"""A local AI worker client.

Pairs with the cloud control plane, claims typed jobs and executes them on the
authorized local machine. This is the real device side of the worker protocol:
it never accepts a shell command, only a typed job contract.

Usage:
    python local/worker_client.py pair --api http://localhost:8000 \
        --device <id> --code <code> --fingerprint <fp>
    python local/worker_client.py run --api http://localhost:8000 \
        --token <token> --model qwen2.5-coder:14b
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request

OLLAMA = os.environ.get("OLLAMA_URL", "http://localhost:11434/v1")


def _request(method: str, url: str, body: dict | None = None,
             token: str | None = None) -> dict:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    if data:
        req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            return json.load(resp)
    except urllib.error.HTTPError as exc:
        raise SystemExit(f"HTTP {exc.code}: {exc.read()[:400].decode(errors='replace')}")


def pair(api: str, device: str, code: str, fingerprint: str) -> dict:
    return _request("POST", f"{api}/worker/pair", {
        "device_id": device, "pairing_code": code, "fingerprint": fingerprint,
    })


def heartbeat(api: str, token: str) -> dict:
    return _request("POST", f"{api}/worker/heartbeat", {}, token=token)


def rotate(api: str, token: str) -> dict:
    return _request("POST", f"{api}/worker/rotate", {}, token=token)


def claim(api: str, token: str, limit: int = 1) -> list[dict]:
    return _request("POST", f"{api}/worker/jobs/claim", {"limit": limit},
                    token=token).get("items", [])


def progress(api: str, token: str, job_id: str, stage: str, detail: str) -> dict:
    return _request("POST", f"{api}/worker/jobs/{job_id}/progress",
                    {"stage": stage, "detail": detail}, token=token)


def complete(api: str, token: str, job_id: str, key: str, result: dict) -> dict:
    return _request("POST", f"{api}/worker/jobs/{job_id}/complete",
                    {"idempotency_key": key, "result": result}, token=token)


def local_inference(model: str, prompt: str) -> str:
    """Run the job locally. Only ever called for a typed inference contract."""
    body = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "stream": False,
        "options": {"temperature": 0},
    }
    req = urllib.request.Request(
        f"{OLLAMA}/chat/completions", data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=600) as resp:
        data = json.load(resp)
    return data["choices"][0]["message"]["content"]


def run(api: str, token: str, model: str) -> None:
    jobs = claim(api, token)
    if not jobs:
        print("no jobs")
        return
    for job in jobs:
        job_id = job["id"]
        capability = job.get("capability")
        payload = job.get("payload") or {}
        if capability != "TEXT_INFERENCE":
            print(f"skip unsupported capability {capability}")
            continue
        progress(api, token, job_id, "running", "loading local model")
        try:
            output = local_inference(model, payload.get("prompt", ""))
        except Exception as exc:  # noqa: BLE001 - reported, never silent
            progress(api, token, job_id, "failed", f"local inference failed: {exc}")
            raise SystemExit(1)
        key = f"{job_id}:{payload.get('prompt', '')[:16]}"
        out = complete(api, token, job_id, key, {
            "kind": "text_inference",
            "model": model,
            "output": output[:4000],
            "device": token[:8],
        })
        print(json.dumps(out, indent=2))
        # Idempotency: a second completion with the same key returns the result.
        again = complete(api, token, job_id, key, {
            "kind": "text_inference", "model": model, "output": output[:4000],
            "device": token[:8],
        })
        print("duplicate completion ->", again.get("duplicate"))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["pair", "heartbeat", "run", "rotate"])
    parser.add_argument("--api", default="http://localhost:8000")
    parser.add_argument("--device")
    parser.add_argument("--code")
    parser.add_argument("--fingerprint", default="local-mac-1")
    parser.add_argument("--token")
    parser.add_argument("--model", default="qwen2.5-coder:14b")
    args = parser.parse_args()
    if args.action == "pair":
        print(json.dumps(pair(args.api, args.device, args.code, args.fingerprint), indent=2))
    elif args.action == "heartbeat":
        print(json.dumps(heartbeat(args.api, args.token), indent=2))
    elif args.action == "rotate":
        print(json.dumps(rotate(args.api, args.token), indent=2))
    else:
        run(args.api, args.token, args.model)


if __name__ == "__main__":
    main()
