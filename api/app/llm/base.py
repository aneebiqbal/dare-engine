from abc import ABC, abstractmethod

from llm_shared import LLMError

__all__ = ["LLM", "LLMError"]


class LLM(ABC):
    """One provider behind one interface. Nothing else imports a vendor SDK."""

    @abstractmethod
    def complete_json(self, system: str, user: str, schema: dict | None = None, kind: str | None = None) -> dict:
        """Return a JSON object. `schema`, when given, must be satisfied."""

    def complete_text(self, system: str, user: str, kind: str | None = None,
                      model: str | None = None, max_tokens: int | None = None,
                      think: bool | None = None,
                      timeout: float | None = None) -> str:
        """Return a raw artifact (a demonstration page). Providers that only
        speak JSON raise, so a caller never mistakes a wrapper for the artifact."""
        raise LLMError(f"provider '{getattr(self, 'provider', 'unknown')}' cannot return plain text")
