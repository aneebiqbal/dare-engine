"""The deployed-version digest is deterministic and matches the CLI script."""
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))

from app import build_info  # noqa: E402


def test_digest_covers_python_and_migrations_only(tmp_path):
    pkg = tmp_path / "app"
    (pkg / "migrations").mkdir(parents=True)
    (pkg / "__pycache__").mkdir()
    (pkg / "a.py").write_text("x = 1\n")
    (pkg / "migrations" / "0001_init.sql").write_text("select 1;\n")
    (pkg / "__pycache__" / "a.cpython-314.pyc").write_bytes(b"junk")
    (pkg / "clip_templates.json").write_text("{}")   # generated at deploy: ignored
    assert build_info.source_files(str(pkg)) == ["a.py", "migrations/0001_init.sql"]
    first, count = build_info.source_digest(str(pkg))
    assert count == 2 and first == build_info.source_digest(str(pkg))[0]
    (pkg / "a.py").write_text("x = 2\n")
    assert build_info.source_digest(str(pkg))[0] != first
    assert build_info.latest_migration(str(pkg)) == "0001_init.sql"


def test_cli_matches_the_running_process():
    out = subprocess.run([sys.executable, str(ROOT / "scripts" / "source_digest.py")],
                         check=True, capture_output=True, text=True).stdout
    assert build_info.source_digest()[0] in out
