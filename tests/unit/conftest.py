"""Unit tests are hermetic: never inherit a host bridge from .env, and never
wait on the network for a model that is already cached."""
import os
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
# The API and worker import the shared crypto helpers as top-level modules
# (the Docker images copy them next to the app). Tests load them the same way.
sys.path.insert(0, str(ROOT / "shared"))

# `shared/llm.py` and `shared/key_crypto.py` are copied as `llm_shared.py` and
# `key_crypto.py` into the image. Load them under those names for every test.
import importlib.util as _ilu

for _src, _name in ((ROOT / "shared" / "llm.py", "llm_shared"),
                    (ROOT / "shared" / "key_crypto.py", "key_crypto")):
    if _name not in sys.modules:
        _spec = _ilu.spec_from_file_location(_name, _src)
        _mod = _ilu.module_from_spec(_spec)
        _spec.loader.exec_module(_mod)
        sys.modules[_name] = _mod

# pydantic-settings gives the environment precedence over .env, so an empty
# value here keeps the worker's MLX bridge off unless a test opts in.
os.environ["MLX_WHISPER_URL"] = ""
# faster-whisper would otherwise phone home to check the hub even when the
# model is cached; that turns a slow CPU test into a hung one.
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"
