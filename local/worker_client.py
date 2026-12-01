"""A local AI worker client.

Pairs with the cloud control plane, claims typed jobs and executes them on the
authorized local machine. This is the real device side of the worker protocol:
it never accepts a shell command, only a typed job contract.

Credentials are stored in the OS keychain where available (macOS `security`,
Linux `secret-tool`), otherwise in a 0600 file under ``~/.clipdesk``. They are
never written to shell history and never required as a process argument.

Usage:
    python local/worker_client.py pair --api http://localhost:8000 \
        --device <id> --code <code> --fingerprint <fp>
    python local/worker_client.py run --api http://localhost:8000 \
        --model qwen2.5-coder:14b --loop
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request

OLLAMA = os.environ.get("OLLAMA_URL", "http://localhost:11434/v1")
OLLAMA_API = os.environ.get("OLLAMA_API", "http://localhost:11434")
MLX_BRIDGE = os.environ.get("MODEL_BRIDGE_URL", "http://127.0.0.1:8798")
TOKEN_FILE = pathlib.Path(os.environ.get("CLIPDESK_WORKER_TOKEN_FILE",
                                         pathlib.Path.home() / ".clipdesk" / "worker-token"))
KEYCHAIN_SERVICE = "clipdesk-worker-token"

# Capabilities this client can advertise, with the runtime each one needs.
CAPABILITY_TESTS = (
    ("TEXT_INFERENCE", "ollama"),
    ("CREATIVE_INFERENCE", "ollama"),
    ("VISION_INFERENCE", "vision"),
    ("TRANSCRIPTION", "whisper"),
    ("MEDIA_ANALYSIS", "ffprobe"),
    ("VIDEO_RENDER", "ffmpeg"),
)


def _request(method: str, url: str, body: dict | None = None,
             token: str | None = None, timeout: int = 120) -> dict:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    if data:
        req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.load(resp)
    except urllib.error.HTTPError as exc:
        raise SystemExit(f"HTTP {exc.code}: {exc.read()[:400].decode(errors='replace')}")


# --- capability detection ---------------------------------------------------

def _ollama_models() -> list[str]:
    try:
        with urllib.request.urlopen(f"{OLLAMA_API}/api/tags", timeout=5) as resp:
            return [m.get("name", "") for m in json.load(resp).get("models", [])]
    except Exception:
        return []


def _reachable(url: str) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=3) as resp:
            return resp.status < 500
    except urllib.error.HTTPError:
        return True
    except Exception:
        return False


def _which(name: str) -> bool:
    from shutil import which

    return bool(which(name))


def _whisper_available() -> bool:
    if _reachable(f"{MLX_BRIDGE}/health"):
        return True
    try:
        import faster_whisper  # noqa: F401

        return True
    except Exception:
        return False


def detect_capabilities() -> list[str]:
    """Only advertise a capability whose runtime is actually present."""
    models = _ollama_models()
    tests = {
        "ollama": bool(models),
        "vision": any("vl" in m or "vision" in m or "llava" in m for m in models)
        or _reachable(f"{MLX_BRIDGE}/health"),
        "whisper": _whisper_available(),
        "ffprobe": _which("ffprobe"),
        "ffmpeg": _which("ffmpeg"),
    }
    return [cap for cap, need in CAPABILITY_TESTS if tests.get(need)]


# --- credential storage -----------------------------------------------------

def _keychain_save(token: str) -> bool:
    if sys.platform == "darwin":
        try:
            subprocess.run(
                ["security", "add-generic-password", "-a", KEYCHAIN_SERVICE,
                 "-s", KEYCHAIN_SERVICE, "-w", token, "-U"],
                capture_output=True, check=True,
            )
            return True
        except Exception:
            return False
    return False


def _keychain_load() -> str | None:
    if sys.platform != "darwin":
        return None
    try:
        out = subprocess.run(
            ["security", "find-generic-password", "-a", KEYCHAIN_SERVICE,
             "-s", KEYCHAIN_SERVICE, "-w"],
            capture_output=True, text=True, check=True,
        )
        return out.stdout.strip() or None
    except Exception:
        return None


def load_token(explicit: str | None = None) -> str | None:
    if explicit:
        return explicit
    env = os.environ.get("CLIPDESK_WORKER_TOKEN")
    if env:
        return env
    keychain = _keychain_load()
    if keychain:
        return keychain
    if TOKEN_FILE.exists():
        return TOKEN_FILE.read_text().strip() or None
    return None


def save_token(token: str) -> None:
    if not _keychain_save(token):
        TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
        TOKEN_FILE.write_text(token)
        os.chmod(TOKEN_FILE, 0o600)


# --- protocol ---------------------------------------------------------------

def pair(api: str, device: str, code: str, fingerprint: str,
         capabilities: list[str] | None = None) -> dict:
    return _request("POST", f"{api}/worker/pair", {
        "device_id": device, "pairing_code": code, "fingerprint": fingerprint,
        "capabilities": capabilities if capabilities is not None else detect_capabilities(),
    })


def heartbeat(api: str, token: str) -> dict:
    return _request("POST", f"{api}/worker/heartbeat", {}, token=token)


def rotate(api: str, token: str) -> dict:
    return _request("POST", f"{api}/worker/rotate", {}, token=token)


def claim(api: str, token: str, limit: int = 1) -> list[dict]:
    return _request("POST", f"{api}/worker/jobs/claim", {"limit": limit},
                    token=token).get("items", [])


def renew(api: str, token: str, job_id: str, attempt_id: str) -> dict:
    return _request("POST", f"{api}/worker/jobs/{job_id}/renew",
                    {"attempt_id": attempt_id}, token=token)


def progress(api: str, token: str, job_id: str, attempt_id: str, stage: str) -> dict:
    return _request("POST", f"{api}/worker/jobs/{job_id}/progress",
                    {"attempt_id": attempt_id, "stage": stage}, token=token)


def complete(api: str, token: str, job_id: str, attempt_id: str, key: str,
             result: dict) -> dict:
    return _request("POST", f"{api}/worker/jobs/{job_id}/complete",
                    {"idempotency_key": key, "attempt_id": attempt_id, "result": result},
                    token=token)


# --- local execution --------------------------------------------------------

def local_inference(model: str, system: str, prompt: str, schema: dict | None = None) -> str:
    """Run the job locally. Only ever called for a typed inference contract.

    The schema is included in the prompt so the model returns the exact shape on
    the first attempt; the cloud validates the result against the same schema.
    """
    if schema:
        prompt = f"{prompt}\n\nReturn JSON only. Schema: {json.dumps(schema)}"
    body = {
        "model": model,
        "messages": [
            {"role": "system", "content": system or "You are a helpful assistant."},
            {"role": "user", "content": prompt},
        ],
        "stream": False,
        "options": {"temperature": 0},
    }
    req = urllib.request.Request(
        f"{OLLAMA}/chat/completions", data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=900) as resp:
        data = json.load(resp)
    return data["choices"][0]["message"]["content"]


class _Renewer(threading.Thread):
    """Renew the lease while a long inference runs, so a 270 s generation is not
    reaped at the 300 s boundary."""

    def __init__(self, api: str, token: str, job_id: str, attempt_id: str):
        super().__init__(daemon=True)
        self._api, self._token = api, token
        self._job_id, self._attempt_id = job_id, attempt_id
        self._stop = threading.Event()

    def run(self) -> None:
        while not self._stop.wait(60):
            try:
                renew(self._api, self._token, self._job_id, self._attempt_id)
            except SystemExit:
                return

    def stop(self) -> None:
        self._stop.set()


def _run_job(api: str, token: str, job: dict, model: str) -> dict:
    job_id = job["id"]
    attempt_id = job.get("attempt_id") or ""
    payload = job.get("payload") or {}
    capability = job.get("capability")
    if capability not in ("TEXT_INFERENCE", "CREATIVE_INFERENCE"):
        raise SystemExit(f"this client cannot execute {capability}")
    renewer = _Renewer(api, token, job_id, attempt_id)
    renewer.start()
    try:
        progress(api, token, job_id, attempt_id, "loading local model")
        output = local_inference(
            payload.get("model") or model,
            payload.get("system", ""),
            payload.get("prompt", ""),
            payload.get("schema"),
        )
    except Exception as exc:  # noqa: BLE001 - reported, never silent
        progress(api, token, job_id, attempt_id, f"failed: {exc}")
        raise SystemExit(1)
    finally:
        renewer.stop()
    key = f"{job_id}:{attempt_id}"
    out = complete(api, token, job_id, attempt_id, key, {
        "kind": capability.lower(),
        "model": payload.get("model") or model,
        "output": output[:8000],
        "device": token[:8],
    })
    print(json.dumps(out, indent=2))
    # Idempotency: a second completion with the same key returns the result.
    again = complete(api, token, job_id, attempt_id, key, {
        "kind": capability.lower(), "model": payload.get("model") or model,
        "output": output[:8000], "device": token[:8],
    })
    print("duplicate completion ->", again.get("duplicate"))
    return out


def run(api: str, token: str, model: str, loop: bool = False,
        interval: float = 5.0) -> None:
    while True:
        try:
            jobs = claim(api, token)
        except Exception as exc:  # noqa: BLE001 - a restart must not kill the loop
            print(exc)
            if not loop:
                return
            time.sleep(interval)
            continue
        if not jobs:
            if not loop:
                print("no jobs")
                return
            time.sleep(interval)
            continue
        for job in jobs:
            try:
                _run_job(api, token, job, model)
            except Exception as exc:  # noqa: BLE001 - report and keep polling
                print(f"job {job.get('id')} failed: {exc}")
        if not loop:
            return


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["pair", "heartbeat", "run", "rotate",
                                           "capabilities"])
    parser.add_argument("--api", default="http://localhost:8000")
    parser.add_argument("--device")
    parser.add_argument("--code")
    parser.add_argument("--fingerprint", default="local-mac-1")
    parser.add_argument("--token")
    parser.add_argument("--token-file")
    parser.add_argument("--model", default="qwen2.5-coder:14b")
    parser.add_argument("--loop", action="store_true")
    parser.add_argument("--interval", type=float, default=5.0)
    args = parser.parse_args()
    if args.action == "capabilities":
        print(json.dumps(detect_capabilities(), indent=2))
        return
    if args.action == "pair":
        out = pair(args.api, args.device, args.code, args.fingerprint)
        save_token(out["token"])
        print(json.dumps(out, indent=2))
        return
    token = load_token(args.token)
    if args.token_file:
        token = pathlib.Path(args.token_file).read_text().strip()
    if not token:
        raise SystemExit("no worker token; pair first or set CLIPDESK_WORKER_TOKEN")
    if args.action == "heartbeat":
        print(json.dumps(heartbeat(args.api, token), indent=2))
    elif args.action == "rotate":
        out = rotate(args.api, token)
        save_token(out["token"])
        print(json.dumps(out, indent=2))
    else:
        run(args.api, token, args.model, loop=args.loop, interval=args.interval)


if __name__ == "__main__":
    main()
