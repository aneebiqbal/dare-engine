"""Security tests share the per-session scratch database (see tests/isolated_db.py)."""
from __future__ import annotations

import importlib.util as _ilu
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
_api = str(ROOT / "api")
_shared = str(ROOT / "shared")
for _p in (_api, _shared):
    if _p not in sys.path:
        sys.path.insert(0, _p)

_spec = _ilu.spec_from_file_location("isolated_db", ROOT / "tests" / "isolated_db.py")
_mod = _ilu.module_from_spec(_spec)
_spec.loader.exec_module(_mod)
_mod.provision()
