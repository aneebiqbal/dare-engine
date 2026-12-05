"""Telemetry must survive a minimal worker PATH (launchd has no /usr/sbin).

The owner saw GPU, memory, swap and network unavailable while CPU and disk
worked: the sampler shelled out to `sysctl`/`ioreg`/`netstat` by bare name and
the worker's PATH was /opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin.
"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "local"))

import worker_client  # noqa: E402

ABSOLUTE = ("/usr/sbin/sysctl", "/usr/bin/vm_stat", "/usr/sbin/ioreg",
            "/usr/sbin/netstat", "/bin/ps", "/usr/bin/pmset")


def test_probe_commands_are_absolute():
    for const in ("_SYSCTL", "_VM_STAT", "_IOREG", "_NETSTAT", "_PS", "_PMSET"):
        assert getattr(worker_client, const).startswith("/"), const


def test_sampler_uses_absolute_probe_paths(monkeypatch):
    seen: list[str] = []

    def fake_run_text(cmd, timeout=3):
        seen.append(cmd[0])
        return None

    monkeypatch.setattr(worker_client, "_run_text", fake_run_text)
    monkeypatch.setattr(worker_client, "_sysctl", lambda name: seen.append(
        worker_client._SYSCTL) or None)
    monkeypatch.setattr(worker_client, "_ollama_runtime_loaded", lambda: [])
    monkeypatch.setattr(worker_client, "_memory_runtime", lambda: (
        seen.append(worker_client._VM_STAT),
        {"used_bytes": 1, "total_bytes": 2})[1])
    worker_client.TelemetrySampler().sample()
    # The sampler probes Darwin-only interfaces (sysctl/ioreg/pmset) only on
    # macOS; the cross-platform probes (vm_stat/netstat/ps) always run. CI is
    # Linux, so asserting the Darwin set there fails on the platform, not on a
    # bare-name probe.
    cross_platform = (worker_client._VM_STAT, worker_client._NETSTAT,
                      worker_client._PS)
    darwin_only = (worker_client._SYSCTL, worker_client._IOREG,
                   worker_client._PMSET)
    for path in cross_platform + (darwin_only if sys.platform == "darwin" else ()):
        assert path in seen, f"{path} was not called by absolute path"
