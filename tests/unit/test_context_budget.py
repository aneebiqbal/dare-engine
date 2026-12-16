"""Every Clipdesk-owned inference path must bound its context window.

Ollama's OpenAI-compatible endpoint ignores `num_ctx` and allocates the model's
full 65,536-token window: qwen3:4b measured 12.56 GB resident against 3.88 GB at
8,192. A path that reaches `/api/chat` without a window is a memory leak that
only shows up as swap, so it is guarded here rather than discovered in
production.
"""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

# A private module name on purpose: registering `llm_shared` here would replace
# the instance conftest installed, and `app.llm.base` / `app.llm.openai_compat`
# would then bind two different `LLMError` classes (measured: the provider
# conformance test failed only in the full suite).
_spec = importlib.util.spec_from_file_location(
    "_clipdesk_llm_shared_ctx", ROOT / "shared" / "llm.py")
llm_shared = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(llm_shared)

SKIP_DIRS = {".venv", "node_modules", ".git", ".claude", "dist", "build", "__pycache__"}


def _sources():
    for base in ("api", "shared", "worker", "local", "scripts"):
        for path in (ROOT / base).rglob("*.py"):
            if SKIP_DIRS & set(path.parts):
                continue
            yield path


def test_a_kind_gets_the_smallest_window_that_holds_the_work():
    assert llm_shared.task_num_ctx("warmup") == 4096
    assert llm_shared.task_num_ctx("ideate") == 8192
    assert llm_shared.task_num_ctx("script") == 16384


def test_an_unknown_kind_keeps_the_configured_default():
    assert llm_shared.task_num_ctx("never-heard-of-it", 16384) == 16384
    assert llm_shared.task_num_ctx(None, 16384) == 16384


def test_every_direct_ollama_path_sets_a_context_window():
    import re

    offenders = []
    for path in _sources():
        text = path.read_text(errors="replace")
        # A documentation URL is not a call site: LongCat's docs live under
        # .../api/chat, and flagging the link would fail CI for the wrong reason.
        called = re.sub(r"https?://\S+", " ", text)
        if "/api/chat" not in called:
            continue
        if "num_ctx" not in called:
            offenders.append(str(path.relative_to(ROOT)))
    assert not offenders, f"these paths call /api/chat without num_ctx: {offenders}"
