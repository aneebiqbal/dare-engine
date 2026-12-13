"""A local AI worker client.

Pairs with the cloud control plane, claims typed jobs and executes them on the
authorized local machine. This is the real device side of the worker protocol:
it never accepts a shell command, only a typed job contract.

Credentials are stored in the OS keychain where available (macOS `security`,
Linux `secret-tool`), otherwise in a 0600 file under ``~/.clipdesk``. They are
never written to shell history and never required as a process argument.

Usage:
    python local/worker_client.py connect --api https://clipdesk.bpulse.dev/api --code '<code>'
    # Local stack: --api http://127.0.0.1:8000
        (one command: pairs with the one-time code from Settings -> Devices,
         stores the token and keeps running as the worker)
    python local/worker_client.py run --api http://localhost:8000 --loop
    python local/worker_client.py pair --api http://localhost:8000 \
        --device <id> --code <code> --fingerprint <fp>      (administrator flow)

Tokens are stored per API origin, so a second environment never overwrites the
first one's token. `--token-file PATH` keeps the token in that 0600 file and
leaves the keychain untouched.

While `run --loop` is active the client heartbeats every HEARTBEAT_SECONDS,
idle or busy, and attaches a runtime report built only from real local probes
(Ollama inventory and loaded models, MLX bridge, FFmpeg, memory, current job).
`python local/worker_client.py runtime` prints that report without sending it.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import pathlib
import platform
import re
import secrets
import socket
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
WHISPER_MODEL = os.environ.get("MLX_WHISPER_MODEL", "mlx-community/whisper-large-v3-mlx")
CLIENT_VERSION = "3"


def _source_commit() -> str | None:
    """The commit of the checkout this worker was started from, "+dirty" when
    it had uncommitted changes. The LaunchAgent runs from a checkout other
    sessions edit, so this is what proves which worker code is live."""
    here = os.path.dirname(os.path.abspath(__file__))
    try:
        sha = subprocess.run(["git", "-C", here, "rev-parse", "--short", "HEAD"],
                             capture_output=True, text=True, timeout=5).stdout.strip()
        if not sha:
            return None
        dirty = subprocess.run(["git", "-C", here, "status", "--porcelain",
                                "--untracked-files=no", "--", "."],
                               capture_output=True, text=True, timeout=5).stdout.strip()
        return sha + ("+dirty" if dirty else "")
    except Exception:  # noqa: BLE001 - no git: identity unknown, not fatal
        return None


SOURCE_COMMIT = _source_commit()
# The production domain sits behind Cloudflare, which rejects the default
# Python user-agent (403 / error 1010). A named client UA is accepted.
USER_AGENT = "ClipdeskWorker/3 (+local)"
# Tried in order when neither the job's model nor --model is installed here.
# Prefix match against the installed inventory; a `:cloud` alias never matches.
TEXT_MODEL_PREFERENCE = (
    "qwen2.5-coder:14b", "qwen2.5-coder", "qwen3", "qwen2.5", "qwen",
    "llama3", "llama", "mistral", "gemma", "phi", "deepseek",
)
_NOT_TEXT = ("embed", "bge", "minilm", "vl:", "vl-", "vision", "llava", "whisper", "clip")
# Steady liveness interval, idle or busy. The cloud treats a device as offline
# after roughly three missed beats.
# Keep aligned with api/app/worker_protocol.HEARTBEAT_SECONDS.
HEARTBEAT_SECONDS = 10
# Cross-process lock so two worker_client processes on this Mac cannot both
# run heavy inference even if they registered as separate devices.
HEAVY_LOCK_PATH = pathlib.Path(
    os.environ.get("CLIPDESK_HEAVY_LOCK",
                   pathlib.Path.home() / ".clipdesk" / "heavy.lock")
)

# Capabilities this client can advertise, with the runtime each one needs.
CAPABILITY_TESTS = (
    ("TEXT_INFERENCE", "ollama"),
    # Creative is a model capability, not "Ollama is installed": a Mac with only
    # the 4B advertised creative, claimed creative jobs, then failed them after
    # taking the heavy lock (measured). Advertise it only when a model that
    # declares the capability is actually present.
    ("CREATIVE_INFERENCE", "creative"),
    ("VISION_INFERENCE", "vision"),
    ("TRANSCRIPTION", "whisper"),
    ("MEDIA_ANALYSIS", "ffprobe"),
    ("VIDEO_RENDER", "ffmpeg"),
)


class WorkerHTTPError(Exception):
    """The control plane answered with an HTTP error. An ordinary exception, so
    one rejected call never terminates the polling loop."""

    def __init__(self, code: int, detail: str):
        super().__init__(f"HTTP {code}: {detail}")
        self.code = code


# Must match api/app/worker_protocol.WORKER_TOKEN_HEADER. Cloudflare has been
# observed accepting connect but returning 401 for Authorization on claim /
# heartbeat; the custom header is the durable public-API path.
WORKER_TOKEN_HEADER = "X-Clipdesk-Worker-Token"


def _request(method: str, url: str, body: dict | None = None,
             token: str | None = None, timeout: int = 120) -> dict:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    # The production domain is behind Cloudflare, which blocks the default
    # Python user-agent with 403/1010. A named client UA is accepted.
    req.add_header("User-Agent", USER_AGENT)
    if data:
        req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
        req.add_header(WORKER_TOKEN_HEADER, token)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.load(resp)
    except urllib.error.HTTPError as exc:
        detail = exc.read()[:400].decode(errors="replace")
        # Help creators who redeem a prod code against a local/stale API.
        if exc.code == 403 and "connect" in url and "invalid" in detail.lower():
            detail += (" | tip: the --api URL must be the same Clipdesk that "
                       "issued the code (hosted product: "
                       "https://clipdesk.bpulse.dev/api — not localhost:8000)")
        raise WorkerHTTPError(exc.code, detail)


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
        "creative": any("creative" in model_capabilities(m) for m in models),
        "vision": any("vl" in m or "vision" in m or "llava" in m for m in models)
        or _reachable(f"{MLX_BRIDGE}/health"),
        "whisper": _whisper_available(),
        "ffprobe": _which("ffprobe"),
        "ffmpeg": _which("ffmpeg"),
    }
    return [cap for cap, need in CAPABILITY_TESTS if tests.get(need)]


# --- model choice -----------------------------------------------------------

class NoLocalModel(RuntimeError):
    """Nothing on this computer can run the job; the message says what to do."""


def _canon(name: str) -> str:
    name = (name or "").strip().lower()
    return name if ":" in name.rsplit("/", 1)[-1] else f"{name}:latest"


def _is_cloud(name: str) -> bool:
    tag = name.lower().rsplit(":", 1)[-1]
    return tag == "cloud" or tag.endswith("-cloud")


def choose_model(requested: str | None, default: str | None,
                 installed: list[str],
                 capability: str | None = None) -> str | None:
    """The job's model if installed here; else `--model` if installed; else the
    best installed local text model. Never a `:cloud` alias. None = no model.

    ``capability`` (the registry's declared capability, e.g. ``creative``)
    restricts the choice: a creative job is never silently run on a model that
    cannot do creative work (measured: the 4B echoed the prompt, and the coding
    model is not a stand-in). None means no model can do it here."""
    local = {_canon(n): n for n in installed if n and not _is_cloud(n)}

    def able(name: str) -> bool:
        return not capability or capability in model_capabilities(name)

    for wanted in (requested, default):
        if wanted and _canon(wanted) in local and able(local[_canon(wanted)]):
            return local[_canon(wanted)]
    text = [n for key, n in local.items() if not any(mark in key for mark in _NOT_TEXT)]
    if capability:
        text = [n for n in text if able(n)]
    for prefix in TEXT_MODEL_PREFERENCE:
        for name in text:
            if name.lower().startswith(prefix):
                return name
    return text[0] if text else None


_REGISTRY_CAPABILITIES: dict[str, set[str]] | None = None


def model_capabilities(name: str) -> set[str]:
    """The registry's declared capabilities for a model (empty = unknown)."""
    global _REGISTRY_CAPABILITIES
    if _REGISTRY_CAPABILITIES is None:
        caps: dict[str, set[str]] = {}
        try:
            path = (pathlib.Path(__file__).resolve().parents[1]
                    / "shared" / "model_registry.json")
            reg = json.loads(path.read_text(encoding="utf-8"))
            for key, model in (reg.get("models") or {}).items():
                caps[key] = set(model.get("capabilities") or [])
        except Exception:  # noqa: BLE001 - the registry is an optimisation
            caps = {}
        _REGISTRY_CAPABILITIES = caps
    caps = _REGISTRY_CAPABILITIES.get(name)
    if caps is None and ":" in name:
        # `model:tag` and `model` are the same registry entry; an exact-only
        # lookup rejected a capable installed model and failed the job.
        caps = _REGISTRY_CAPABILITIES.get(name.rsplit(":", 1)[0])
    return caps or set()


def resolve_model(requested: str | None, default: str | None,
                  capability: str | None = None) -> str:
    try:
        tags = _get_json(f"{OLLAMA_API}/api/tags")
    except Exception as exc:  # noqa: BLE001
        raise NoLocalModel(
            "Ollama is not reachable on this computer; start it with `ollama serve`"
        ) from exc
    installed = [m.get("name", "") for m in tags.get("models", [])]
    # CLIPDESK_FORCE_MODEL wins so a loaded giant model in the job payload
    # cannot pin the Mac to a multi-minute cold start while runs burn budget.
    forced = (os.environ.get("CLIPDESK_FORCE_MODEL") or "").strip() or None
    chosen = choose_model(forced or requested, default, installed, capability)
    if forced and chosen is None:
        chosen = choose_model(forced, None, installed, capability)
    if chosen is None:
        raise NoLocalModel(
            "no local text model installed; run `ollama pull qwen2.5-coder:14b`"
        )
    return chosen


# --- runtime report (real probes only; unknown stays None) -------------------

_current_job: dict | None = None
_job_lock = threading.Lock()
_ffmpeg_cache: dict | None = None


def _set_current_job(job: dict | None) -> None:
    global _current_job
    with _job_lock:
        _current_job = job


def _get_json(url: str, timeout: float = 4):
    with urllib.request.urlopen(url, timeout=timeout) as resp:
        return json.load(resp)


def _ollama_runtime() -> dict:
    out: dict = {"reachable": False, "models": [], "loaded": []}
    try:
        tags = _get_json(f"{OLLAMA_API}/api/tags")
    except Exception:
        return out
    out["reachable"] = True
    out["models"] = [
        {"name": m.get("name", ""), "size_bytes": int(m.get("size", 0) or 0)}
        for m in tags.get("models", []) if m.get("name")
    ]
    try:
        ps = _get_json(f"{OLLAMA_API}/api/ps")
        out["loaded"] = [
            {"name": m.get("name", ""), "size_bytes": int(m.get("size", 0) or 0)}
            for m in ps.get("models", []) if m.get("name")
        ]
    except Exception:
        pass
    return out


def _mlx_runtime() -> dict:
    """The MLX bridge answers `GET /health` with {ok, compute, model}."""
    try:
        data = _get_json(f"{MLX_BRIDGE}/health", timeout=3)
    except Exception:
        return {"reachable": False, "model": None}
    if not isinstance(data, dict) or not data.get("ok"):
        return {"reachable": False, "model": None}
    return {"reachable": True, "model": data.get("model")}


def _whisper_runtime(mlx: dict) -> dict:
    slug = WHISPER_MODEL.replace("/", "--")
    cache = pathlib.Path.home() / ".cache" / "huggingface" / "hub"
    try:
        downloaded = any(cache.glob(f"models--{slug}*"))
    except Exception:
        downloaded = None
    if mlx.get("reachable"):
        return {"available": True, "engine": "mlx",
                "model": mlx.get("model") or WHISPER_MODEL, "downloaded": downloaded}
    try:
        import importlib.util

        local = importlib.util.find_spec("faster_whisper") is not None
    except Exception:
        local = False
    if local:
        return {"available": True, "engine": "faster_whisper", "model": None,
                "downloaded": None}
    return {"available": False, "engine": None, "model": WHISPER_MODEL,
            "downloaded": downloaded}


def _ffmpeg_runtime() -> dict:
    global _ffmpeg_cache
    if _ffmpeg_cache is not None:
        return _ffmpeg_cache
    from shutil import which

    path = which("ffmpeg")
    if not path:
        return {"present": False, "version": None}
    version = None
    try:
        first = subprocess.run(
            [path, "-version"], capture_output=True, text=True, timeout=5,
        ).stdout.splitlines()[0]
        match = re.match(r"ffmpeg version (\S+)", first)
        version = match.group(1) if match else None
    except Exception:
        pass
    _ffmpeg_cache = {"present": True, "version": version}
    return _ffmpeg_cache


def _memory_runtime() -> dict | None:
    """Total and used physical memory, or None when it cannot be measured."""
    try:
        if sys.platform == "darwin":
            total = int(subprocess.run(
                [_SYSCTL, "-n", "hw.memsize"], capture_output=True, text=True,
                timeout=3, check=True,
            ).stdout.strip())
            stat = subprocess.run(
                [_VM_STAT], capture_output=True, text=True, timeout=3, check=True,
            ).stdout
            page = int(re.search(r"page size of (\d+) bytes", stat).group(1))
            pages = {
                key.strip(): int(value)
                for key, value in re.findall(r"^(.+?):\s+(\d+)\.?$", stat, re.M)
            }
            used = page * (
                pages.get("Pages active", 0)
                + pages.get("Pages wired down", 0)
                + pages.get("Pages occupied by compressor", 0)
            )
            return {"total_bytes": total, "used_bytes": min(used, total)}
        info = {}
        for line in pathlib.Path("/proc/meminfo").read_text().splitlines():
            key, _, rest = line.partition(":")
            info[key] = int(rest.split()[0]) * 1024
        total = info["MemTotal"]
        return {"total_bytes": total, "used_bytes": total - info["MemAvailable"]}
    except Exception:
        return None


def _maintenance_runtime() -> dict | None:
    """The device maintenance agent's last report, or None if it never ran."""
    try:
        data = json.loads((pathlib.Path.home() / ".clipdesk" / "maintenance.json")
                          .read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def collect_runtime(default_model: str | None = None) -> dict:
    mlx = _mlx_runtime()
    with _job_lock:
        job = dict(_current_job) if _current_job else None
    return {
        "ollama": _ollama_runtime(),
        "mlx": mlx,
        "whisper": _whisper_runtime(mlx),
        "ffmpeg": _ffmpeg_runtime(),
        "memory": _memory_runtime(),
        "job": job,
        # The device maintenance agent's last run, so Activity can show real
        # cleanup activity instead of a claim that none exists.
        "maintenance": _maintenance_runtime(),
        "client": {
            "version": CLIENT_VERSION,
            "commit": SOURCE_COMMIT,
            "platform": f"{platform.system()} {platform.machine()}",
            "default_model": default_model,
            "heartbeat_seconds": HEARTBEAT_SECONDS,
        },
    }


# --- live hardware telemetry (root-free probes; unknown stays None) ----------
#
# Evaluated 2026-12-03:
# - asitop (MIT) reads `sudo powermetrics`: it needs root, so it is not used.
# - macmon (MIT, Apple silicon) reads the same sensors through private IOKit
#   APIs WITHOUT root. When it is on PATH its CPU temperature is used; it is
#   not installed by this client (`brew install macmon` is the owner's call).
# - Everything else comes from built-ins: Mach host_statistics (CPU), vm_stat
#   (memory), sysctl (pressure, swap), ioreg IOAccelerator (GPU utilisation and
#   GPU memory, no root on Apple silicon), netstat -ib (network), ps (ClipDesk's
#   own processes), shutil.disk_usage, Ollama /api/ps (model memory).
# One sample costs a few subprocess calls (~30-60 ms) every TELEMETRY_SECONDS.
# Whole-computer figures ("system") and ClipDesk's own processes ("clipdesk")
# are reported separately.

TELEMETRY_SECONDS = float(os.environ.get("CLIPDESK_TELEMETRY_SECONDS", "3") or 3)
TELEMETRY_POST_SECONDS = float(os.environ.get("CLIPDESK_TELEMETRY_POST_SECONDS", "5") or 5)
TELEMETRY_ENABLED = os.environ.get("CLIPDESK_TELEMETRY", "1").strip() not in ("0", "false", "no")
_PRESSURE_LEVEL = {1: "normal", 2: "warning", 4: "critical"}
# Keep aligned with api.app.telemetry defer_heavy_for_memory / thresholds.
# Only critical blocks new claims. Warning is normal while a large local model
# is resident; deferring on warning meant the worker never claimed the job the
# model was loaded for, and runs burned their budget waiting.
_ELEVATED_MEM_PRESSURE = frozenset({"critical"})
_SWAP_SATURATED_RATIO = float(os.environ.get("CLIPDESK_SWAP_SATURATED_RATIO", "0.90"))
# Emergency stop when swap is nearly full. Overridable for cert/ops when the
# host is swap-heavy but still responsive (large resident editors).
_SWAP_EMERGENCY_RATIO = float(os.environ.get("CLIPDESK_SWAP_EMERGENCY_RATIO", "0.95"))
MEM_PRESSURE_DEFER_REASON = "mem_pressure_elevated"
_OLLAMA_PROCS = ("ollama", "llama-server", "ollama_llama_server")
_current_live: "LiveOutput | None" = None
_last_tps: float | None = None


# Absolute paths: a paired worker can run under launchd with a minimal PATH
# (no /usr/sbin), which silently made GPU, memory, swap and network telemetry
# unavailable while CPU and disk still worked.
_SYSCTL = "/usr/sbin/sysctl"
_VM_STAT = "/usr/bin/vm_stat"
_IOREG = "/usr/sbin/ioreg"
_NETSTAT = "/usr/sbin/netstat"
_PS = "/bin/ps"
_PMSET = "/usr/bin/pmset"


def _run_text(cmd: list[str], timeout: float = 3) -> str | None:
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return None
    return out.stdout if out.returncode == 0 else None


def _sysctl(name: str) -> str | None:
    out = _run_text([_SYSCTL, "-n", name])
    return out.strip() if out else None


def local_memory_admission_signals() -> tuple[str | None, int | None, int | None]:
    """Current VM pressure and swap for local admission gating (darwin only)."""
    if sys.platform != "darwin":
        return None, None, None
    level = _sysctl("kern.memorystatus_vm_pressure_level")
    pressure = _PRESSURE_LEVEL.get(int(level)) if level and level.isdigit() else None
    swap_used, swap_total = parse_swapusage(_sysctl("vm.swapusage"))
    return pressure, swap_used, swap_total


def defer_heavy_for_memory(
    *,
    mem_pressure: str | None = None,
    swap_used_bytes: int | None = None,
    swap_total_bytes: int | None = None,
) -> bool:
    ratio = None
    if (
        swap_used_bytes is not None
        and swap_total_bytes is not None
        and swap_total_bytes > 0
    ):
        ratio = swap_used_bytes / swap_total_bytes
    if mem_pressure in _ELEVATED_MEM_PRESSURE:
        return True
    # The OS label outranks the swap counter except near a genuinely full swap
    # file. macOS swap is sticky (it reports historical paging, not current
    # need), so a fixed 0.95 tier starved every heavy claim on a Mac reporting
    # `normal` at 96% swap. Mirrors api.app.telemetry.defer_heavy_for_memory.
    if mem_pressure in ("normal", "warning"):
        limit = 0.99 if mem_pressure == "normal" else _SWAP_EMERGENCY_RATIO
        return ratio is not None and ratio >= limit
    if ratio is not None and ratio >= _SWAP_EMERGENCY_RATIO:
        return True
    if ratio is not None and ratio >= _SWAP_SATURATED_RATIO:
        return True
    return False


def local_defer_heavy_admission() -> bool:
    pressure, swap_used, swap_total = local_memory_admission_signals()
    return defer_heavy_for_memory(
        mem_pressure=pressure, swap_used_bytes=swap_used, swap_total_bytes=swap_total,
    )


_MB = {"K": 1024, "M": 1024**2, "G": 1024**3, "T": 1024**4}


def parse_swapusage(text: str | None) -> tuple[int | None, int | None]:
    """`total = 16384.00M  used = 15613.88M  free = ...` -> bytes."""
    if not text:
        return None, None
    found = {}
    for key, num, unit in re.findall(r"(total|used)\s*=\s*([\d.]+)([KMGT])", text):
        found[key] = int(float(num) * _MB[unit])
    return found.get("used"), found.get("total")


def parse_ioreg_gpu(text: str | None) -> tuple[float | None, int | None]:
    """GPU 'Device Utilization %' and 'In use system memory' from ioreg."""
    if not text:
        return None, None
    util = re.search(r'"Device Utilization %"\s*=\s*(\d+)', text)
    mem = re.search(r'"In use system memory"\s*=\s*(\d+)', text)
    return (float(util.group(1)) if util else None,
            int(mem.group(1)) if mem else None)


def parse_netstat(text: str | None) -> tuple[int, int] | None:
    """Total (rx, tx) bytes over physical interfaces' link rows."""
    if not text:
        return None
    rx = tx = 0
    seen = False
    for line in text.splitlines()[1:]:
        cols = line.split()
        if len(cols) < 11 or not cols[2].startswith("<Link#"):
            continue
        if not re.match(r"(en|eth|wl)\d", cols[0]):
            continue
        try:
            rx += int(cols[6])
            tx += int(cols[9])
            seen = True
        except ValueError:
            continue
    return (rx, tx) if seen else None


def parse_ps(text: str | None, own_pid: int) -> dict:
    """ClipDesk's own processes: this worker and the Ollama runtime."""
    out = {"worker_cpu_pct": None, "worker_rss_bytes": None,
           "ollama_cpu_pct": None, "ollama_rss_bytes": None}
    if not text:
        return out
    o_cpu = o_rss = 0.0
    found = False
    for line in text.splitlines():
        cols = line.split(None, 3)
        if len(cols) < 4:
            continue
        try:
            pid, cpu, rss = int(cols[0]), float(cols[1]), int(cols[2]) * 1024
        except ValueError:
            continue
        name = os.path.basename(cols[3].strip()).lower()
        if pid == own_pid:
            out["worker_cpu_pct"], out["worker_rss_bytes"] = cpu, rss
        elif name in _OLLAMA_PROCS:
            o_cpu += cpu
            o_rss += rss
            found = True
    if found:
        out["ollama_cpu_pct"], out["ollama_rss_bytes"] = round(o_cpu, 1), int(o_rss)
    return out


class _CpuTicks:
    """Whole-machine CPU % from Mach host_statistics (no subprocess)."""

    def __init__(self) -> None:
        self._prev: tuple[int, ...] | None = None
        self._fn = None
        if sys.platform == "darwin":
            try:
                import ctypes
                import ctypes.util

                lib = ctypes.CDLL(ctypes.util.find_library("System") or "/usr/lib/libSystem.B.dylib")
                self._host = lib.mach_host_self()
                self._ctypes = ctypes
                self._fn = lib.host_statistics
            except Exception:  # noqa: BLE001 - CPU stays Unavailable
                self._fn = None

    def ticks(self) -> tuple[int, ...] | None:
        if self._fn is None:
            return None
        c = self._ctypes
        arr = (c.c_uint * 4)()
        count = c.c_uint(4)
        if self._fn(self._host, 3, c.cast(arr, c.POINTER(c.c_int)), c.byref(count)) != 0:
            return None
        return tuple(arr)  # user, system, idle, nice

    def percent(self) -> float | None:
        now = self.ticks()
        prev, self._prev = self._prev, now
        if now is None or prev is None:
            return None
        busy = (now[0] - prev[0]) + (now[1] - prev[1]) + (now[3] - prev[3])
        total = busy + (now[2] - prev[2])
        return round(100.0 * busy / total, 1) if total > 0 else None


class TelemetrySampler:
    """Cheap periodic samples of this computer and of ClipDesk's processes."""

    def __init__(self) -> None:
        self._cpu = _CpuTicks()
        self._cpu.percent()  # prime
        self._net: tuple[float, int, int] | None = None
        self._total_mem: int | None = None
        self._macmon = _which("macmon")

    def _memory(self) -> tuple[int | None, int | None]:
        mem = _memory_runtime()
        if not mem:
            return None, None
        return mem.get("used_bytes"), mem.get("total_bytes")

    def _network(self) -> tuple[float | None, float | None]:
        totals = parse_netstat(_run_text([_NETSTAT, "-ib"]))
        now = time.monotonic()
        prev, self._net = self._net, ((now, *totals) if totals else None)
        if not totals or not prev or now - prev[0] <= 0:
            return None, None
        dt = now - prev[0]
        return (round(max(0, totals[0] - prev[1]) / dt, 1),
                round(max(0, totals[1] - prev[2]) / dt, 1))

    def _temperature(self) -> float | None:
        if not self._macmon:
            return None
        out = _run_text([self._macmon, "pipe", "-s", "1", "-i", "200"], timeout=4)
        try:
            temp = json.loads((out or "").strip().splitlines()[-1]).get("temp") or {}
            value = temp.get("cpu_temp_avg")
            return round(float(value), 1) if isinstance(value, (int, float)) and value > 0 else None
        except (ValueError, IndexError, AttributeError):
            return None

    def sample(self) -> dict:
        darwin = sys.platform == "darwin"
        used, total = self._memory()
        pressure = None
        swap_used = swap_total = None
        gpu_pct = gpu_mem = None
        thermal = None
        if darwin:
            level = _sysctl("kern.memorystatus_vm_pressure_level")
            pressure = _PRESSURE_LEVEL.get(int(level)) if level and level.isdigit() else None
            swap_used, swap_total = parse_swapusage(_sysctl("vm.swapusage"))
            gpu_pct, gpu_mem = parse_ioreg_gpu(
                _run_text([_IOREG, "-r", "-d", "1", "-c", "IOAccelerator"]))
            therm = _run_text([_PMSET, "-g", "therm"]) or ""
            if "No thermal warning level has been recorded" in therm:
                thermal = "nominal"
            elif re.search(r"thermal warning level", therm, re.I):
                thermal = "serious"
        try:
            disk = shutil_disk_usage(str(pathlib.Path.home()))
            disk_free, disk_total = disk.free, disk.total
        except OSError:
            disk_free = disk_total = None
        rx, tx = self._network()
        own = parse_ps(_run_text([_PS, "-A", "-o", "pid=,%cpu=,rss=,comm="]), os.getpid())
        loaded = _ollama_runtime_loaded()
        model_mem = sum(int(m.get("vram_bytes") or m.get("size_bytes") or 0) for m in loaded) if loaded is not None else None
        live = _current_live
        tps = None
        if live is not None:
            try:
                tps = live.snapshot().get("tokens_per_second")
            except Exception:  # noqa: BLE001
                tps = None
        with _job_lock:
            job = dict(_current_job) if _current_job else None
        try:
            load_1m = round(os.getloadavg()[0], 2)
        except OSError:
            load_1m = None
        return {
            "at": time.time(),
            "system": {
                "cpu_pct": self._cpu.percent(), "gpu_pct": gpu_pct,
                "mem_used_bytes": used, "mem_total_bytes": total,
                "mem_pressure": pressure,
                "swap_used_bytes": swap_used, "swap_total_bytes": swap_total,
                "disk_free_bytes": disk_free, "disk_total_bytes": disk_total,
                "gpu_mem_bytes": gpu_mem, "temp_c": self._temperature(),
                "thermal": thermal, "net_rx_bps": rx, "net_tx_bps": tx,
                "load_1m": load_1m,
            },
            "clipdesk": {
                **own,
                "model_mem_bytes": model_mem,
                "models_loaded": loaded or [],
                "tokens_per_second": tps,
                "last_tokens_per_second": _last_tps,
                "active_slots": 1 if job else 0,
                "slots_total": 1,
                "job": ({"id": job.get("id"), "task": job.get("task"), "model": job.get("model")}
                        if job else None),
            },
            "sources": {
                "cpu": "host_statistics" if self._cpu._fn else None,
                "gpu": "ioreg" if gpu_pct is not None else None,
                "temp": "macmon" if self._macmon else None,
                "memory": "vm_stat", "swap": "sysctl" if swap_total is not None else None,
                "network": "netstat" if rx is not None else None,
                "processes": "ps",
            },
        }


def shutil_disk_usage(path: str):
    import shutil

    return shutil.disk_usage(path)


def _ollama_runtime_loaded() -> list[dict] | None:
    """Loaded models with their memory; None when Ollama does not answer."""
    try:
        ps = _get_json(f"{OLLAMA_API}/api/ps", timeout=2)
    except Exception:  # noqa: BLE001
        return None
    return [
        {"name": m.get("name", ""), "size_bytes": int(m.get("size", 0) or 0),
         "vram_bytes": int(m.get("size_vram", 0) or 0)}
        for m in ps.get("models", []) if m.get("name")
    ]


def post_telemetry(api: str, token: str, samples: list[dict]) -> dict:
    return _request("POST", f"{api}/worker/heartbeat/telemetry",
                    {"samples": samples, "sent_at": time.time()}, token=token, timeout=10)


class _Telemetry(threading.Thread):
    """Sample every TELEMETRY_SECONDS, post every TELEMETRY_POST_SECONDS.

    Never blocks the job loop. A control plane without the endpoint (404/405,
    an older deployment) is retried after ten minutes; a failed post keeps at
    most the last 20 samples."""

    def __init__(self, api: str, token: str) -> None:
        super().__init__(daemon=True)
        self._api, self._token = api, token
        self._stop = threading.Event()
        self._pending: list[dict] = []
        self._muted_until = 0.0
        self.sent = 0

    def run(self) -> None:
        sampler = TelemetrySampler()
        last_post = 0.0
        while not self._stop.wait(TELEMETRY_SECONDS):
            try:
                self._pending.append(sampler.sample())
            except Exception as exc:  # noqa: BLE001 - a probe must never kill the worker
                print(f"telemetry sample failed: {type(exc).__name__}: {exc}", flush=True)
            self._pending = self._pending[-20:]
            now = time.monotonic()
            if now - last_post < TELEMETRY_POST_SECONDS or now < self._muted_until:
                continue
            last_post = now
            try:
                post_telemetry(self._api, self._token, self._pending)
                self.sent += len(self._pending)
                self._pending = []
            except WorkerHTTPError as exc:
                if exc.code in (404, 405):
                    self._muted_until = now + 600
                    self._pending = []
            except Exception:  # noqa: BLE001 - network blips are expected
                pass

    def stop(self) -> None:
        self._stop.set()


# --- credential storage -----------------------------------------------------
#
# One token per API origin ("profile"). The pre-profile single keychain item /
# file is only ever read, as a fallback, and never overwritten or deleted.

def api_profile(api: str) -> str:
    """A short stable id for an API origin (scheme://host:port)."""
    origin = (api or "").strip().rstrip("/").lower()
    return hashlib.sha256(origin.encode()).hexdigest()[:12]


def _profile_account(api: str) -> str:
    return f"{KEYCHAIN_SERVICE}:{api_profile(api)}"


def _profile_file(api: str) -> pathlib.Path:
    return TOKEN_FILE.with_name(f"{TOKEN_FILE.name}-{api_profile(api)}")


def _keychain_save(token: str, account: str) -> bool:
    if sys.platform != "darwin" or account == KEYCHAIN_SERVICE:
        return False        # the legacy item is never written
    try:
        subprocess.run(
            ["security", "add-generic-password", "-a", account,
             "-s", KEYCHAIN_SERVICE, "-w", token, "-U"],
            capture_output=True, check=True,
        )
        return True
    except Exception:
        return False


def _keychain_load(account: str = KEYCHAIN_SERVICE) -> str | None:
    if sys.platform != "darwin":
        return None
    try:
        out = subprocess.run(
            ["security", "find-generic-password", "-a", account,
             "-s", KEYCHAIN_SERVICE, "-w"],
            capture_output=True, text=True, check=True,
        )
        return out.stdout.strip() or None
    except Exception:
        return None


def _read_file(path: pathlib.Path) -> str | None:
    try:
        return path.read_text().strip() or None
    except OSError:
        return None


def _write_private(path: pathlib.Path, token: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as handle:
        handle.write(token)
    os.chmod(path, 0o600)


def load_token(explicit: str | None = None, api: str | None = None,
               token_file: str | None = None) -> str | None:
    if explicit:
        return explicit
    if token_file:          # an explicit file is the only source: no keychain
        return _read_file(pathlib.Path(token_file).expanduser())
    env = os.environ.get("CLIPDESK_WORKER_TOKEN")
    if env:
        return env
    if api:
        token = _keychain_load(_profile_account(api)) or _read_file(_profile_file(api))
        if token:
            return token
    # Pre-profile storage: still valid for the API it was paired with.
    return _keychain_load() or _read_file(TOKEN_FILE)


def save_token(token: str, api: str | None = None,
               token_file: str | None = None) -> str:
    """Store the token and return where it went (a label, never the token)."""
    if token_file:
        path = pathlib.Path(token_file).expanduser()
        _write_private(path, token)
        return f"file {path}"
    if api and _keychain_save(token, _profile_account(api)):
        return "system keychain"
    path = _profile_file(api) if api else TOKEN_FILE.with_name(TOKEN_FILE.name + "-default")
    _write_private(path, token)
    return f"file {path}"


# --- protocol ---------------------------------------------------------------

def pair(api: str, device: str, code: str, fingerprint: str,
         capabilities: list[str] | None = None) -> dict:
    return _request("POST", f"{api}/worker/pair", {
        "device_id": device, "pairing_code": code, "fingerprint": fingerprint,
        "capabilities": capabilities if capabilities is not None else detect_capabilities(),
    })


def connect(api: str, code: str, fingerprint: str | None = None,
            capabilities: list[str] | None = None) -> dict:
    """Redeem a one-time connect code; the device identity is derived here."""
    return _request("POST", f"{api}/worker/connect", {
        "code": code,
        "fingerprint": fingerprint or device_fingerprint(),
        "capabilities": capabilities if capabilities is not None else detect_capabilities(),
    }, timeout=30)


def device_fingerprint() -> str:
    host = re.sub(r"[^A-Za-z0-9.-]+", "-", socket.gethostname().split(".")[0])[:40] or "device"
    return f"{host}-{secrets.token_hex(6)}"


def heartbeat(api: str, token: str, runtime: dict | None = None) -> dict:
    """Liveness beat. A control plane that predates runtime reporting ignores
    the extra field, so the same call works against old and new servers."""
    body = {"runtime": runtime} if runtime is not None else {}
    return _request("POST", f"{api}/worker/heartbeat", body, token=token, timeout=15)


def fail(api: str, token: str, job_id: str, attempt_id: str, error: str) -> dict:
    return _request("POST", f"{api}/worker/jobs/{job_id}/fail",
                    {"attempt_id": attempt_id, "error": error[:500]}, token=token)


def rotate(api: str, token: str) -> dict:
    return _request("POST", f"{api}/worker/rotate", {}, token=token)


# The model this device ran last. Sent with each claim so the server prefers a
# job for the same model and keeps it resident instead of reloading between
# compatible calls (measured: a 75 s reload between two creative jobs).
_last_model: str | None = None


def claim(api: str, token: str, limit: int = 1) -> dict:
    """Return the claim payload (`items`, optional `deferred` / `reason`)."""
    return _request("POST", f"{api}/worker/jobs/claim",
                    {"limit": limit, "client_version": CLIENT_VERSION,
                     "preferred_model": _last_model or ""},
                    token=token)


def renew(api: str, token: str, job_id: str, attempt_id: str,
          extend_seconds: float | None = None) -> dict:
    body = {"attempt_id": attempt_id}
    if extend_seconds:
        # A call that is still writing may ask for more of its generation
        # window; the cloud grants it within a bounded total.
        body["extend_seconds"] = int(extend_seconds)
    return _request("POST", f"{api}/worker/jobs/{job_id}/renew", body, token=token)


def progress(api: str, token: str, job_id: str, attempt_id: str, stage: str) -> dict:
    return _request("POST", f"{api}/worker/jobs/{job_id}/progress",
                    {"attempt_id": attempt_id, "stage": stage}, token=token)


def stream_update(api: str, token: str, job_id: str, attempt_id: str,
                  live: dict) -> dict:
    return _request("POST", f"{api}/worker/jobs/{job_id}/stream",
                    {"attempt_id": attempt_id, **live}, token=token, timeout=10)


def complete(api: str, token: str, job_id: str, attempt_id: str, key: str,
             result: dict) -> dict:
    return _request("POST", f"{api}/worker/jobs/{job_id}/complete",
                    {"idempotency_key": key, "attempt_id": attempt_id, "result": result},
                    token=token)


# --- local execution --------------------------------------------------------

# Native Ollama chat, not the OpenAI-compatible route. The native route reports
# real token counts (the compatible route does not carry `eval_count`, so every
# usage figure used to read zero), and it accepts the controls that decide local
# latency: thinking on/off, a schema-constrained output, the context window and
# how long a model stays loaded between pipeline stages. Each control is an
# environment setting, so a measured default can change without a code change.
# Empty means "do not send it" — Ollama's own default applies.
# Defaults measured on this owner's M3 Max with the real recorded ideation
# prompt (qwen3.8:27b-mlx): thinking on as before = 296 s, 7,287 tokens of which
# ~16,000 characters were hidden reasoning; thinking off + schema format = 83 s,
# 1,308 tokens, valid JSON, same 4 candidates (done_reason "stop", not cut off).
# Thinking off WITHOUT the schema format broke the JSON, so they ship together.
# Set CLIPDESK_OLLAMA_THINK=true / CLIPDESK_OLLAMA_FORMAT= (empty) to revert.
OLLAMA_THINK = os.environ.get("CLIPDESK_OLLAMA_THINK", "false").strip().lower()      # true | false | ""
OLLAMA_FORMAT = os.environ.get("CLIPDESK_OLLAMA_FORMAT", "schema").strip().lower()   # schema | json | ""
OLLAMA_NUM_CTX = int(os.environ.get("CLIPDESK_OLLAMA_NUM_CTX", "0") or 0)
OLLAMA_KEEP_ALIVE = os.environ.get("CLIPDESK_OLLAMA_KEEP_ALIVE", "").strip()
# Absolute ceiling for one call. A job's own deadline (`deadline_epoch`, set by
# the cloud from the run's remaining budget) is normally shorter and wins.
INFERENCE_TIMEOUT = 900
# A job with less time than this left is failed instead of started: the cloud
# has already stopped waiting, and starting would hold the heavy lock for an
# answer nobody reads.
MIN_START_SECONDS = 15

_THINK_BLOCK = re.compile(r"<think>.*?</think>", re.S | re.I)
_THINK_OPEN = re.compile(r"<think>.*?(</think>|$)", re.S | re.I)
# Models that rejected a control once; it is not sent to them again in this
# process, so a non-thinking model pays the rejected round trip only once.
_NO_THINK: set[str] = set()
_NO_FORMAT: set[str] = set()


def _ollama_usage(data: dict) -> dict:
    """Token counts and durations from a native `/api/chat` response."""
    eval_ns = int(data.get("eval_duration") or 0)
    completion = int(data.get("eval_count") or 0)
    return {
        "prompt_tokens": int(data.get("prompt_eval_count") or 0),
        "completion_tokens": completion,
        "latency_ms": int((data.get("total_duration") or 0) / 1_000_000),
        "load_ms": int((data.get("load_duration") or 0) / 1_000_000),
        # Prompt evaluation is what a first token waits for; reported apart
        # from load and generation so a slow call can be attributed.
        "prompt_eval_ms": int((data.get("prompt_eval_duration") or 0) / 1_000_000),
        "eval_ms": int(eval_ns / 1_000_000),
        "tokens_per_second": (round(completion / (eval_ns / 1e9), 1)
                              if completion and eval_ns else None),
    }


def _chat_body(model: str, system: str, prompt: str, schema: dict | None) -> dict:
    options: dict = {"temperature": 0}
    if OLLAMA_NUM_CTX > 0:
        options["num_ctx"] = OLLAMA_NUM_CTX
    body: dict = {
        "model": model,
        "messages": [
            {"role": "system", "content": system or "You are a helpful assistant."},
            {"role": "user", "content": prompt},
        ],
        "stream": False,
        "options": options,
    }
    if OLLAMA_THINK in ("true", "false") and model not in _NO_THINK:
        body["think"] = OLLAMA_THINK == "true"
    if OLLAMA_KEEP_ALIVE:
        body["keep_alive"] = OLLAMA_KEEP_ALIVE
    if schema and model not in _NO_FORMAT:
        if OLLAMA_FORMAT == "schema":
            body["format"] = schema
        elif OLLAMA_FORMAT == "json":
            body["format"] = "json"
    return body


def _post_chat(body: dict, timeout: float) -> dict:
    req = urllib.request.Request(
        f"{OLLAMA_API}/api/chat", data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.load(resp)


class Cancelled(RuntimeError):
    """The cloud no longer wants this answer (the owner cancelled the run, or
    the lease moved). Generation stops at once instead of holding the Mac."""


# How often the live output is sent while the model writes. Each post also
# renews the lease, so the owner sees text appear within about two seconds.
LIVE_POST_SECONDS = float(os.environ.get("CLIPDESK_LIVE_POST_SECONDS", "1.5") or 1.5)
# Mirror live progress on this terminal (tok/s, chars). Off with CLIPDESK_LOCAL_LOG=0.
LOCAL_LOG = os.environ.get("CLIPDESK_LOCAL_LOG", "1").strip() not in ("0", "false", "no")
# How much extra generation time to request when a write outruns its window.
EXTEND_SECONDS = float(os.environ.get("CLIPDESK_EXTEND_SECONDS", "300") or 300)


class LiveOutput:
    """Shared state between the streaming reader and the poster thread.

    The poster runs from the moment the request is sent, so the time spent
    waiting for Ollama (another request ahead of it, a model loading) is
    visible as "waiting for the model" instead of silence.
    """

    def __init__(self, post=None, model: str | None = None,
                 interval: float = LIVE_POST_SECONDS, on_extend=None):
        self._post = post
        # Asked for more generation time when the window runs low mid-write.
        self.on_extend = on_extend
        self._last_extend = 0.0
        self.model = model
        self.interval = interval
        self.parts: list[str] = []
        self.tokens = 0
        self.thinking_chars = 0
        self.started = time.monotonic()
        self.first_token: float | None = None
        self.cancelled = False
        self._response = None
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    # -- reader side
    def add(self, piece: str, thinking: str = "") -> None:
        with self._lock:
            if (piece or thinking) and self.first_token is None:
                self.first_token = time.monotonic()
            if piece or thinking:
                self.tokens += 1
            if piece:
                self.parts.append(piece)
            self.thinking_chars += len(thinking or "")

    def attach(self, response) -> None:
        self._response = response
        if self.cancelled:
            self._abort()

    def text(self) -> str:
        with self._lock:
            return "".join(self.parts)

    def snapshot(self) -> dict:
        now = time.monotonic()
        with self._lock:
            text = "".join(self.parts)
            tokens = self.tokens
            first = self.first_token
        gen_seconds = (now - first) if first else 0
        # Only generated content leaves this computer: a model that inlines
        # its reasoning writes "<think>…</think>" first; it is never posted,
        # finished or not (an unterminated block is cut to the end).
        text = _THINK_OPEN.sub("", text)
        return {
            "text": text[-6000:], "chars": len(text), "tokens": tokens,
            "elapsed_ms": int((now - self.started) * 1000),
            "first_token_ms": int((first - self.started) * 1000) if first else None,
            "tokens_per_second": round(tokens / gen_seconds, 1) if gen_seconds > 1 else None,
            "model": self.model,
            "phase": "writing" if first else "waiting",
        }

    # -- poster side
    def start(self) -> None:
        if self._post is None and not LOCAL_LOG:
            return
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self) -> None:
        while not self._stop.wait(self.interval):
            self.post_now()

    def post_now(self) -> None:
        if self.cancelled:
            return
        snap = self.snapshot()
        if LOCAL_LOG:
            tps = snap.get("tokens_per_second")
            tps_s = f"{tps} tok/s" if isinstance(tps, (int, float)) else "…"
            print(
                f"  [{snap.get('phase')}] {snap.get('model') or '?'} "
                f"{snap.get('tokens') or 0} tok · {snap.get('chars') or 0} chars · "
                f"{tps_s} · {snap.get('elapsed_ms') or 0} ms",
                flush=True,
            )
        if self._post is None:
            return
        try:
            self._post(snap)
        except WorkerHTTPError as exc:
            if exc.code == 409:
                self.cancelled = True
                self._abort()
            elif exc.code in (404, 405):
                self._post = None  # an older cloud without live output
        except Exception:  # noqa: BLE001 - live output is best effort
            pass

    def _abort(self) -> None:
        response = self._response
        if response is not None:
            try:
                response.close()  # Ollama stops generating when the socket closes
            except Exception:  # noqa: BLE001
                pass

    def stop(self) -> None:
        self._stop.set()

    def request_extension(self, seconds: float, *, min_gap: float = 60.0) -> float:
        """Ask the cloud for more generation time while this call is writing.

        Returns the granted seconds (0 when refused or asked too soon). The
        grant pushes the local deadline out, so a slow model that is still
        producing text finishes instead of dying mid-sentence."""
        if self.on_extend is None:
            return 0.0
        now = time.monotonic()
        if now - self._last_extend < min_gap:
            return 0.0
        self._last_extend = now
        try:
            granted = float(self.on_extend(seconds) or 0)
        except Exception:  # noqa: BLE001 - an extension is best effort
            return 0.0
        return granted if granted > 0 else 0.0


def _stream_chat(body: dict, timeout: float, live: LiveOutput) -> dict:
    """Native streaming chat. Returns the final chunk with the joined content,
    so callers see the same shape as the non-streaming call."""
    body = {**body, "stream": True}
    req = urllib.request.Request(
        f"{OLLAMA_API}/api/chat", data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
    )
    deadline = time.monotonic() + timeout
    # Ask for more window once the remaining time drops below this, so a slow
    # generation that is still producing text is extended instead of killed.
    extend_after = max(10.0, min(60.0, timeout * 0.2))
    final: dict = {}
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        live.attach(resp)
        try:
            for raw in resp:
                if live.cancelled:
                    break
                line = raw.strip()
                if not line:
                    continue
                chunk = json.loads(line)
                if chunk.get("error"):
                    raise RuntimeError(str(chunk["error"])[:300])
                message = chunk.get("message") or {}
                live.add(message.get("content") or "", message.get("thinking") or "")
                if chunk.get("done"):
                    final = chunk
                    break
                remaining = deadline - time.monotonic()
                if remaining < extend_after:
                    granted = live.request_extension(EXTEND_SECONDS)
                    if granted:
                        deadline += granted
                        continue
                    raise TimeoutError(
                        "the job's deadline passed while the model was writing")
        except (ValueError, OSError, AttributeError):
            # AttributeError: response.fp is None after abort() closes the
            # socket mid-read (cancel, kickstart, or a second local worker).
            if not live.cancelled:
                raise
    if live.cancelled:
        raise Cancelled("the run was cancelled; generation stopped")
    final = dict(final)
    final["message"] = {"content": live.text()}
    return final


def local_inference(model: str, system: str, prompt: str, schema: dict | None = None,
                    timeout: float = INFERENCE_TIMEOUT,
                    live: LiveOutput | None = None) -> tuple[str, dict]:
    """Run the job locally. Only ever called for a typed inference contract.

    The schema is included in the prompt so the model returns the exact shape on
    the first attempt, and — when `CLIPDESK_OLLAMA_FORMAT=schema` — also passed
    as Ollama's `format`, which constrains generation to it. The cloud validates
    the result against the same schema either way. Returns the text and the
    real token/duration usage reported by Ollama.
    """
    if schema:
        prompt = f"{prompt}\n\nReturn JSON only. Schema: {json.dumps(schema)}"
    body = _chat_body(model, system, prompt, schema)
    started = time.monotonic()
    while True:
        try:
            data = _stream_chat(body, timeout, live) if live is not None \
                else _post_chat(body, timeout)
            break
        except urllib.error.HTTPError as exc:
            # A model that rejects an optional control (a non-thinking model
            # given `think`, or a schema Ollama cannot compile) loses only that
            # control, remembered per model; anything else is a real failure.
            if exc.code != 400:
                raise
            if "think" in body:
                body.pop("think")
                _NO_THINK.add(model)
            elif "format" in body:
                body.pop("format")
                _NO_FORMAT.add(model)
            else:
                raise
    message = data.get("message") or {}
    # With `think` unset, some builds inline the reasoning in the content; the
    # cloud's JSON parser takes the first "{", so never hand it a think block.
    text = _THINK_BLOCK.sub("", message.get("content") or "").strip()
    usage = _ollama_usage(data)
    usage["thinking_chars"] = (live.thinking_chars if live is not None
                               else len(message.get("thinking") or ""))
    # Ollama's total_duration excludes time the request waited inside Ollama
    # (another request ahead, a model swap); the wall time is what the user
    # waited, and the difference is the queue.
    usage["wall_ms"] = int((time.monotonic() - started) * 1000)
    if live is not None and live.first_token is not None:
        usage["first_token_ms"] = int((live.first_token - live.started) * 1000)
    return text, usage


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
            except WorkerHTTPError:
                return  # the lease is gone; completion will be fenced
            except Exception:
                continue  # transient network error; try again next tick

    def stop(self) -> None:
        self._stop.set()


class _Heartbeat(threading.Thread):
    """Beat every HEARTBEAT_SECONDS for the life of the process, idle or
    mid-inference, carrying the runtime report."""

    def __init__(self, api: str, token: str, model: str,
                 every: float = HEARTBEAT_SECONDS):
        super().__init__(daemon=True)
        self._api, self._token, self._model, self._every = api, token, model, every
        self._stop = threading.Event()
        self.unauthorized = False

    def beat(self) -> None:
        try:
            heartbeat(self._api, self._token, collect_runtime(self._model))
        except WorkerHTTPError as exc:
            if exc.code == 401:
                self.unauthorized = True
            print(f"heartbeat rejected: {exc}", flush=True)
        except Exception as exc:  # noqa: BLE001 - network blips are expected
            print(f"heartbeat failed: {type(exc).__name__}: {exc}", flush=True)

    def run(self) -> None:
        self.beat()
        while not self._stop.wait(self._every):
            self.beat()

    def stop(self) -> None:
        self._stop.set()


def _report_now(api: str, token: str, model: str | None) -> None:
    """Send a runtime report right away (job started / finished) without
    delaying the job; the steady 20 s beat continues independently."""
    def send() -> None:
        try:
            heartbeat(api, token, collect_runtime(model))
        except Exception:  # noqa: BLE001 - the next regular beat will carry it
            pass

    threading.Thread(target=send, daemon=True).start()


def _job_timeout(payload: dict, now: float | None = None) -> float | None:
    """Seconds this job may run, or None when its deadline has already passed.

    The cloud stamps `deadline_epoch` from the run's remaining budget. Honouring
    it here is what actually frees the Mac: the cloud stopping its own wait does
    not stop a generation that is already running. Ollama aborts the generation
    when the request's connection closes on timeout. An older cloud that sends
    no deadline keeps the absolute ceiling.
    """
    deadline = payload.get("deadline_epoch")
    if not isinstance(deadline, (int, float)):
        return float(INFERENCE_TIMEOUT)
    remaining = float(deadline) - (time.time() if now is None else now)
    if remaining < MIN_START_SECONDS:
        return None
    return min(float(INFERENCE_TIMEOUT), remaining)


def _run_job(api: str, token: str, job: dict, model: str | None) -> dict:
    job_id = job["id"]
    attempt_id = job.get("attempt_id") or ""
    payload = job.get("payload") or {}
    capability = job.get("capability")

    def report_failure(message: str) -> None:
        try:
            fail(api, token, job_id, attempt_id, message)
        except Exception:  # noqa: BLE001 - an older server has no /fail route
            try:
                progress(api, token, job_id, attempt_id, f"failed: {message}")
            except Exception:  # noqa: BLE001
                pass

    if capability == "TRANSCRIPTION":
        return _run_transcription(api, token, job)
    if capability not in ("TEXT_INFERENCE", "CREATIVE_INFERENCE"):
        report_failure(f"this client cannot execute {capability}")
        raise RuntimeError(f"this client cannot execute {capability}")
    try:
        required = "creative" if capability == "CREATIVE_INFERENCE" else None
        use_model = resolve_model(payload.get("model"), model, required)
        global _last_model
        _last_model = use_model
    except NoLocalModel as exc:
        report_failure(str(exc))
        raise RuntimeError(str(exc)) from exc
    timeout = _job_timeout(payload)
    if timeout is None:
        message = ("the run's deadline passed before this device could start the "
                   "job; nothing was generated")
        report_failure(message)
        raise RuntimeError(message)
    stage = payload.get("stage") or payload.get("research_stage")
    _set_current_job({
        "id": job_id, "kind": capability, "model": use_model,
        "task": payload.get("kind") if isinstance(payload.get("kind"), str) else None,
        "stage": stage if isinstance(stage, str) else None,
    })
    _report_now(api, token, model)
    if payload.get("warm"):
        # ``_run_job`` published this job above; a warm-up that defers on memory
        # pressure raises before its own finally, so clear it here too or the
        # next runtime report shows a job that is no longer running.
        try:
            return _run_warm(api, token, job, use_model, timeout)
        finally:
            _set_current_job(None)
    renewer = _Renewer(api, token, job_id, attempt_id)
    renewer.start()
    # The "running on" stage is a lease renewal and a label: ~1-3 s of round
    # trips to the control plane's database that used to sit between the claim
    # and the model starting, on every call. It is sent alongside instead.
    _in_background(progress, api, token, job_id, attempt_id,
                   f"running on {use_model}"[:80])
    live = LiveOutput(
        post=lambda snap: stream_update(api, token, job_id, attempt_id, snap),
        on_extend=lambda secs: (renew(api, token, job_id, attempt_id,
                                      extend_seconds=secs).get("extended_seconds") or 0),
        model=use_model,
    )
    global _current_live, _last_tps
    _current_live = live
    try:
        live.start()
        output, usage = local_inference(
            use_model,
            payload.get("system", ""),
            payload.get("prompt", ""),
            payload.get("schema"),
            timeout=timeout,
            live=live,
        )
    except Cancelled as exc:
        # The cloud already failed the job; nothing to report back.
        print(f"job {job_id} stopped: {exc}", flush=True)
        raise RuntimeError(str(exc)) from exc
    except Exception as exc:  # noqa: BLE001 - reported, never silent
        report_failure(f"{type(exc).__name__}: {exc}")
        raise RuntimeError(f"{type(exc).__name__}: {exc}") from exc
    finally:
        _current_live = None
        live.stop()
        renewer.stop()
        _set_current_job(None)
        _report_now(api, token, model)
    if isinstance(usage.get("tokens_per_second"), (int, float)):
        _last_tps = usage["tokens_per_second"]
    requested = payload.get("model")
    out = complete(api, token, job_id, attempt_id, f"{job_id}:{attempt_id}", {
        "kind": capability.lower(),
        "model": use_model,
        "requested_model": requested,
        # Never a silent substitution: the cloud asked for one model, and if the
        # device ran another it says so on the job where the request is recorded.
        "substituted": bool(requested) and _canon(use_model) != _canon(requested),
        "output": output[:24000],
        "usage": usage,
    })
    print(json.dumps({
        "id": out.get("id"), "status": out.get("status"),
        "model": use_model, "chars": len(output),
        "prompt_tokens": usage.get("prompt_tokens"),
        "completion_tokens": usage.get("completion_tokens"),
        "tokens_per_second": usage.get("tokens_per_second"),
    }), flush=True)
    return out


def _download(url: str, token: str, dest: str, timeout: int = 900) -> None:
    """Stream a device-authenticated artifact to disk."""
    import shutil

    req = urllib.request.Request(url)
    req.add_header("User-Agent", USER_AGENT)
    req.add_header("Authorization", f"Bearer {token}")
    req.add_header(WORKER_TOKEN_HEADER, token)
    with urllib.request.urlopen(req, timeout=timeout) as resp, open(dest, "wb") as out:
        shutil.copyfileobj(resp, out)


def _run_transcription(api: str, token: str, job: dict) -> dict:
    """Transcribe a recording on this device and report the real words.

    The server enqueues; this device resolves the owner's media over the
    authenticated worker route, loads Whisper, transcribes once, reuses those
    words for moment detection, and returns them. The server writes the result.
    """
    import tempfile

    job_id = job["id"]
    attempt_id = job.get("attempt_id") or ""
    payload = job.get("payload") or {}
    recording_id = payload.get("recording_id")
    if not recording_id:
        raise RuntimeError("the transcription job has no recording_id")
    _set_current_job({"id": job_id, "kind": "TRANSCRIPTION", "model": None,
                      "task": "transcribe", "stage": "fetch"})
    progress(api, token, job_id, attempt_id, "fetching the recording")
    root = pathlib.Path(__file__).resolve().parents[1]
    if str(root / "worker") not in sys.path:
        sys.path.insert(0, str(root / "worker"))
    renewer = _Renewer(api, token, job_id, attempt_id)
    renewer.start()
    with tempfile.TemporaryDirectory(prefix="transcribe-") as tmp:
        media = str(pathlib.Path(tmp) / "recording.mp4")
        _download(f"{api}/worker/recordings/{recording_id}/file", token, media)
        progress(api, token, job_id, attempt_id, "transcribing")
        from clip.transcribe import transcribe, unload
        words = transcribe(media)
        transcript = [{"start": round(w.start, 3), "end": round(w.end, 3),
                       "text": w.text} for w in words]
        unload()
        progress(api, token, job_id, attempt_id, "finding moments")
        from clip.detect import detect_moments
        candidates, _compute = detect_moments(
            media, top_n=int(payload.get("top_n", 6)), words=words)
        moments = [c.as_dict() for c in candidates]
    renewer.stop()
    out = complete(api, token, job_id, attempt_id, f"{job_id}:{attempt_id}",
                   {"kind": "transcription", "transcript": transcript,
                    "moments": moments})
    print(json.dumps({"id": out.get("id"), "status": out.get("status"),
                      "words": len(transcript), "moments": len(moments)}),
          flush=True)
    return out


def _in_background(fn, *args) -> None:
    """Fire-and-forget control-plane call; a failure is not the job's."""
    def run() -> None:
        try:
            fn(*args)
        except Exception:  # noqa: BLE001 - best effort, the lease renewer follows
            pass
    threading.Thread(target=run, daemon=True).start()


def warm_model(model: str, prefix: dict | None = None,
               timeout: float = 120) -> dict:
    """Load ``model``; with ``prefix``, also evaluate that system prompt and
    leading user text, for runners that reuse a prompt head (llama.cpp models
    do; the 27B MLX runner measured here does not, so the cloud sends none).

    Measured on this Mac (docs/model-benchmark-2026-12-03.md): the 27B and
    the 14B do not fit in memory together, so each run's first call to
    either paid a 5-10 s load; the cloud now asks for it while it is still
    retrieving. Nothing is generated beyond one token."""
    started = time.monotonic()
    if isinstance(prefix, dict) and prefix.get("prompt"):
        body = _chat_body(model, str(prefix.get("system") or ""),
                          str(prefix["prompt"]), None)
        body["options"] = {**body["options"], "num_predict": 1}
        data = _post_chat(body, timeout)
    else:
        payload: dict = {"model": model, "prompt": ""}
        if OLLAMA_KEEP_ALIVE:
            payload["keep_alive"] = OLLAMA_KEEP_ALIVE
        if OLLAMA_NUM_CTX > 0:
            payload["options"] = {"num_ctx": OLLAMA_NUM_CTX}
        req = urllib.request.Request(
            f"{OLLAMA_API}/api/generate", data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.load(resp)
    usage = _ollama_usage(data)
    usage["wall_ms"] = int((time.monotonic() - started) * 1000)
    usage["warm"] = True
    return usage


def _run_warm(api: str, token: str, job: dict, use_model: str, timeout: float) -> dict:
    job_id, attempt_id = job["id"], job.get("attempt_id") or ""
    payload = job.get("payload") or {}
    if local_defer_heavy_admission():
        message = "elevated memory pressure; warm-up deferred"
        try:
            fail(api, token, job_id, attempt_id, message)
        except Exception:  # noqa: BLE001
            pass
        raise RuntimeError(message)
    _set_current_job({"id": job_id, "kind": job.get("capability"), "model": use_model,
                      "task": "warmup", "stage": None})
    try:
        usage = warm_model(use_model, payload.get("prefix"), timeout=min(timeout, 120))
    except Exception as exc:  # noqa: BLE001 - reported, never silent
        try:
            fail(api, token, job_id, attempt_id, f"warm-up failed: {type(exc).__name__}: {exc}")
        except Exception:  # noqa: BLE001
            pass
        raise RuntimeError(f"warm-up failed: {exc}") from exc
    finally:
        _set_current_job(None)
        _report_now(api, token, use_model)
    out = complete(api, token, job_id, attempt_id, f"{job_id}:{attempt_id}", {
        "kind": str(job.get("capability") or "").lower(), "model": use_model,
        "requested_model": payload.get("model"), "output": '{"ok": true}',
        "usage": usage,
    })
    print(json.dumps({"id": out.get("id"), "status": out.get("status"),
                      "model": use_model, "warm": True,
                      "load_ms": usage.get("load_ms")}), flush=True)
    return out


def _try_heavy_lock():
    """Non-blocking exclusive flock for this physical Mac. None if busy."""
    import fcntl

    HEAVY_LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
    handle = open(HEAVY_LOCK_PATH, "a+", encoding="utf-8")
    try:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        handle.close()
        return None
    handle.seek(0)
    handle.truncate()
    handle.write(f"pid={os.getpid()}\n")
    handle.flush()
    return handle


def _release_heavy_lock(handle) -> None:
    if handle is None:
        return
    import fcntl

    try:
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
    finally:
        handle.close()


# How long a claimed job waits for the machine's model lock before it is failed
# and left for another device. A real heavy job can run for minutes, so this is
# a bound on waiting, not on the job: the worker never holds the lock while it
# is idle, so an idle machine is never the reason this expires.
HEAVY_LOCK_WAIT_SECONDS = float(
    os.environ.get("CLIPDESK_HEAVY_LOCK_WAIT", "120") or 120)


def _wait_heavy_lock(seconds: float | None = None, poll: float = 0.25):
    """Wait up to ``seconds`` for the machine's model lock. None on timeout.

    The lock is taken only when a job is actually about to run, never across a
    claim or an idle sleep (measured 2026-12-08: the production worker held it
    continuously while idle, so a co-located LOCAL_DIRECT call waited ~667 s).
    """
    deadline = time.monotonic() + max(0.0, float(
        HEAVY_LOCK_WAIT_SECONDS if seconds is None else seconds))
    while True:
        lock = _try_heavy_lock()
        if lock is not None:
            return lock
        if time.monotonic() >= deadline:
            return None
        time.sleep(min(poll, max(0.0, deadline - time.monotonic())))


# A paired Mac that idle-sleeps cannot take work: measured on 2026-12-03 the
# owner's Mac (system sleep after 1 min) slept for ~15 min at a time and woke
# for ~45 s, so queued research waited, runs hit their deadlines and the
# managed database dropped every open connection. While the worker runs it
# holds a macOS "prevent idle system sleep" assertion (on AC power; the
# display may still sleep). It ends with the worker process. Opt out with
# CLIPDESK_KEEP_AWAKE=0.
KEEP_AWAKE = os.environ.get("CLIPDESK_KEEP_AWAKE", "1").strip() not in ("0", "false", "no")


def keep_awake():
    """Start `caffeinate` bound to this process; returns the Popen or None."""
    if not KEEP_AWAKE or sys.platform != "darwin" or not _which("caffeinate"):
        return None
    try:
        return subprocess.Popen(
            ["caffeinate", "-i", "-s", "-w", str(os.getpid())],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
    except OSError:
        return None


# A research run asks for its next model call a few seconds after the last
# one finished (its control plane reads the answer, validates it and queues
# the next part). For this long after a job, an idle device polls every
# HOT_POLL_SECONDS instead of the configured interval, so that next call is
# picked up at once instead of after up to a full interval.
HOT_WINDOW_SECONDS = float(os.environ.get("CLIPDESK_HOT_WINDOW_SECONDS", "45") or 45)
HOT_POLL_SECONDS = float(os.environ.get("CLIPDESK_HOT_POLL_SECONDS", "0.5") or 0.5)


def idle_delay(interval: float, last_job_at: float | None,
               now: float | None = None) -> float:
    """Seconds to wait before the next claim when there was nothing to do."""
    if last_job_at is None:
        return interval
    now = time.monotonic() if now is None else now
    if now - last_job_at <= HOT_WINDOW_SECONDS:
        return min(interval, HOT_POLL_SECONDS)
    return interval


# An idle device has no reason to keep a 20 GB model resident. Ollama's own
# keep_alive releases it a few minutes after the last call, but a parked run or
# a model left loaded by a benchmark can hold it far longer. After this many
# seconds with no job the worker unloads everything and reclaims the memory; a
# new job reloads it, which the hot poll already anticipates.
IDLE_UNLOAD_SECONDS = float(os.environ.get("CLIPDESK_IDLE_UNLOAD_SECONDS", "600") or 600)


def unload_idle_models() -> int:
    """Unload every resident Ollama model. Best-effort: returns how many were
    released, and never raises (an unload failure is not a job failure)."""
    try:
        ps = _get_json(f"{OLLAMA_API}/api/ps", timeout=5)
    except Exception:  # noqa: BLE001 - no Ollama, nothing to release
        return 0
    released = 0
    for model in ps.get("models", []) or []:
        name = model.get("name")
        if not name:
            continue
        try:
            req = urllib.request.Request(
                f"{OLLAMA_API}/api/generate",
                data=json.dumps({"model": name, "keep_alive": 0}).encode(),
                headers={"Content-Type": "application/json"},
            )
            with urllib.request.urlopen(req, timeout=60) as resp:
                resp.read()
            released += 1
        except Exception:  # noqa: BLE001
            pass
    return released


def run(api: str, token: str, model: str | None, loop: bool = False,
        interval: float = 5.0, drain: bool = False) -> None:
    """Poll and execute jobs. With ``drain``, stop claiming once the current
    request has finished and its result is persisted, then exit cleanly."""
    awake = keep_awake() if loop else None
    if awake is not None:
        print("keeping this Mac awake while the worker runs "
              "(CLIPDESK_KEEP_AWAKE=0 to allow sleep)", flush=True)
    beat = _Heartbeat(api, token, model) if loop else None
    telemetry = _Telemetry(api, token) if loop and TELEMETRY_ENABLED else None
    if telemetry is not None:
        telemetry.start()
    if beat is not None:
        beat.start()
        print(f"worker online: polling {api} every {interval:g}s, "
              f"heartbeat every {HEARTBEAT_SECONDS}s", flush=True)
    last_job_at: float | None = None
    while True:
        if drain:
            # Only reached between jobs: a claimed request always runs to
            # completion (and persists) before the next loop iteration.
            print("drain complete: no further claims, stopping", flush=True)
            return
        if beat is not None and beat.unauthorized:
            # Exit 78 (EX_CONFIG): permanent until the owner re-pairs. LaunchAgent
            # KeepAlive must use SuccessfulExit=false so this does not crash-loop.
            print("the worker token was rejected (expired or revoked); "
                  "pair again via Settings → Devices, then: "
                  "python local/worker_client.py connect --api <url> --code <code>",
                  flush=True)
            raise SystemExit(78)
        # Claim and idle WITHOUT the machine's model lock. Holding it across a
        # network call or a sleep starves a co-located LOCAL_DIRECT caller (the
        # measured ~667 s wait): the lock protects one model call, not the loop.
        if local_defer_heavy_admission():
            if not loop:
                print(MEM_PRESSURE_DEFER_REASON)
                return
            if LOCAL_LOG:
                p, _, _ = local_memory_admission_signals()
                print(f"deferring claim: memory pressure {p or 'swap-saturated'}", flush=True)
            time.sleep(interval)
            continue
        try:
            claimed = claim(api, token)
        except WorkerHTTPError as exc:
            if exc.code == 401:
                print("the worker token was rejected (expired or revoked); "
                      "pair again via Settings → Devices", flush=True)
                raise SystemExit(78)
            print(exc, flush=True)
            if not loop:
                return
            # 426: this client is too old for the server. Only an update
            # fixes it, so ask again rarely instead of every interval.
            # 403 after repeated auth failures: back off hard.
            if exc.code == 426:
                time.sleep(max(interval, 300))
            elif exc.code in (403, 429):
                time.sleep(max(interval, 60))
            else:
                time.sleep(interval)
            continue
        except Exception as exc:  # noqa: BLE001 - a restart must not kill the loop
            print(f"{type(exc).__name__}: {exc}", flush=True)
            if not loop:
                return
            time.sleep(interval)
            continue
        # claim() historically returned a list; the API now returns a dict.
        if isinstance(claimed, dict):
            if claimed.get("deferred"):
                reason = claimed.get("reason") or "device busy"
                if not loop:
                    print(reason)
                    return
                if LOCAL_LOG:
                    print(reason, flush=True)
                time.sleep(interval)
                continue
            jobs = claimed.get("items") or []
        else:
            jobs = claimed or []
        if not jobs:
            if not loop:
                print("no jobs")
                return
            if (IDLE_UNLOAD_SECONDS > 0 and last_job_at is not None
                    and time.monotonic() - last_job_at >= IDLE_UNLOAD_SECONDS):
                released = unload_idle_models()
                if released and LOCAL_LOG:
                    print(f"idle {IDLE_UNLOAD_SECONDS:.0f}s: "
                          f"unloaded {released} resident model(s)", flush=True)
            time.sleep(idle_delay(interval, last_job_at))
            continue
        for job in jobs:
            if LOCAL_LOG:
                payload = job.get("payload") if isinstance(job.get("payload"), dict) else {}
                print(
                    f"claimed {job.get('id')} "
                    f"kind={job.get('capability') or payload.get('kind') or '?'} "
                    f"model={payload.get('model') or model or 'auto'}",
                    flush=True,
                )
            # The lock is taken only for the model call itself and released the
            # moment it finishes. A job that cannot get the machine within the
            # bound is failed so another device can run it; the worker never
            # holds the lock while waiting for its own next claim.
            lock = _wait_heavy_lock()
            if lock is None:
                message = (f"the machine's model lock was busy for "
                           f"{HEAVY_LOCK_WAIT_SECONDS:.0f}s; another device "
                           f"can run this job")
                print(f"job {job.get('id')} failed: {message}", flush=True)
                try:
                    fail(api, token, job["id"], job.get("attempt_id") or "", message)
                except Exception:  # noqa: BLE001 - an older server has no /fail route
                    pass
                continue
            try:
                _run_job(api, token, job, model)
            except Exception as exc:  # noqa: BLE001 - report and keep polling
                print(f"job {job.get('id')} failed: {exc}", flush=True)
            finally:
                _release_heavy_lock(lock)
            last_job_at = time.monotonic()
        if not loop:
            return


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["connect", "pair", "heartbeat", "run", "rotate",
                                           "capabilities", "runtime", "telemetry"])
    parser.add_argument("--api", default="http://localhost:8000")
    parser.add_argument("--device")
    parser.add_argument("--code")
    parser.add_argument("--fingerprint")
    parser.add_argument("--token")
    parser.add_argument("--token-file")
    parser.add_argument("--model", default=None,
                        help="preferred local model; default: the job's model, "
                             "else the best installed one")
    parser.add_argument("--loop", action="store_true")
    parser.add_argument("--no-run", action="store_true",
                        help="connect only; do not start the worker loop")
    parser.add_argument("--interval", type=float, default=5.0)
    parser.add_argument("--drain", action="store_true",
                        help="finish the request this worker already owns, "
                             "persist it, then stop claiming and exit")
    parser.add_argument("--once", action="store_true",
                        help="telemetry: print one sample and exit (nothing is sent)")
    args = parser.parse_args()
    args.api = args.api.rstrip("/")
    try:
        _dispatch(args)
    except WorkerHTTPError as exc:
        raise SystemExit(str(exc))
    except KeyboardInterrupt:
        raise SystemExit("worker stopped")


def _public(out: dict) -> dict:
    return {k: v for k, v in out.items() if k != "token"}


def _dispatch(args) -> None:
    if args.action == "runtime":
        print(json.dumps(collect_runtime(args.model), indent=2))
        return
    if args.action == "capabilities":
        print(json.dumps(detect_capabilities(), indent=2))
        return
    if args.action == "telemetry" and args.once:
        sampler = TelemetrySampler()
        time.sleep(1.0)  # CPU and network are rates: two readings
        sampler._network()
        time.sleep(1.0)
        print(json.dumps(sampler.sample(), indent=2))
        return
    if args.action == "connect":
        code = args.code or os.environ.get("CLIPDESK_CONNECT_CODE")
        if not code:
            raise SystemExit("--code is required (copy the command from Settings -> Devices)")
        out = connect(args.api, code, args.fingerprint)
        where = save_token(out["token"], args.api, args.token_file)
        # The token is stored, never echoed.
        print(f"connected as \"{out.get('name') or 'this computer'}\"; "
              f"token stored in {where}", flush=True)
        if args.no_run:
            return
        run(args.api, out["token"], args.model, loop=True, interval=args.interval)
        return
    if args.action == "pair":
        if not args.device or not args.code:
            raise SystemExit("pair needs --device and --code; or use `connect --code`")
        out = pair(args.api, args.device, args.code,
                   args.fingerprint or device_fingerprint())
        save_token(out["token"], args.api, args.token_file)
        print(json.dumps(_public(out), indent=2))
        return
    token = load_token(args.token, args.api, args.token_file)
    if not token:
        raise SystemExit("no worker token for this API; connect first "
                         "(Settings -> Devices) or set CLIPDESK_WORKER_TOKEN")
    if args.action == "heartbeat":
        print(json.dumps(
            heartbeat(args.api, token, collect_runtime(args.model)), indent=2))
    elif args.action == "telemetry":
        # Telemetry only: samples and posts, never claims a job, never takes
        # the heavy-execution lock and never keeps the Mac awake.
        t = _Telemetry(args.api, token)
        t.start()
        print(f"sending telemetry to {args.api} every {TELEMETRY_POST_SECONDS:g}s "
              f"(sampled every {TELEMETRY_SECONDS:g}s)", flush=True)
        while t.is_alive():
            t.join(60)
    elif args.action == "rotate":
        out = rotate(args.api, token)
        save_token(out["token"], args.api, args.token_file)
        print(json.dumps(_public(out), indent=2))
    else:
        run(args.api, token, args.model, loop=args.loop, interval=args.interval,
            drain=args.drain)


if __name__ == "__main__":
    main()
