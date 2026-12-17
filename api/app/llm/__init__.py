from ..config import settings
from .base import LLM, LLMError
from .recorded import RecordedLLM
from .stub import StubLLM


def get_llm() -> LLM:
    from ..keys import resolve
    from ..settings_store import get as stored

    provider = (stored("llm_provider") or settings.llm_provider or "").lower()
    if provider == "openai":
        from .openai_compat import OpenAICompatibleLLM

        return OpenAICompatibleLLM(
            stored("llm_base_url") or settings.llm_base_url,
            resolve("llm"),
            stored("llm_model") or settings.llm_model,
            settings.llm_timeout,
            num_ctx=getattr(settings, "ollama_num_ctx", None),
            native_ollama=(getattr(settings, "ollama_native", True)
                           and settings.llm_is_local),
        )
    if provider == "recorded":
        # A recorded reply is a development fixture, not a live inference. It is
        # replayed only when the deployment explicitly opts in; a distributed
        # build that still carries the setting gets the honest stub refusal.
        if not getattr(settings, "allow_sample_fixtures", False):
            return StubLLM()
        return RecordedLLM(settings.llm_recorded_response)
    return StubLLM()


__all__ = ["LLM", "LLMError", "get_llm"]
