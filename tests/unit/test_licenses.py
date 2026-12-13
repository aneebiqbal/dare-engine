"""The upstream licence gate must pass and the provenance manifest must be honest."""
import json
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]


def test_licence_gate_passes():
    proc = subprocess.run([sys.executable, "scripts/check_licenses.py"], cwd=ROOT,
                          capture_output=True, text=True)
    assert proc.returncode == 0, proc.stdout + proc.stderr


def test_manifest_records_blocked_and_adapted_sources():
    data = json.loads((ROOT / "docs/mission-018/provenance/upstream-sources.json").read_text())
    sources = {s["repository"]: s for s in data["sources"]}
    assert sources["https://github.com/webadderallorg/Recordly"]["use"] == "blocked-reference"
    assert sources["https://github.com/DharambirAgrawal/clip-agent"]["use"] == "blocked-reference"
    glide = sources["https://github.com/madesh-ops/glide-recorder"]
    assert glide["use"] == "adapted"
    assert glide["revision"] == "225b6d88c7940f1cf78a32cf366c487dc660442c"
    assert glide["destination"] == "api/app/studio_core.py"


def test_licence_texts_are_vendored():
    licences = ROOT / "docs/mission-018/provenance/LICENSES"
    for name in ("GLIDE-LICENSE-MIT", "GLIDE-LICENSE-APACHE", "OPENSCREEN-LICENSE-MIT"):
        assert (licences / name).is_file()
