"""Shared FastAPI dependency providers (overridable in tests)."""

from app.services.llm_router import LLMRouter


def get_llm_router() -> LLMRouter:
    """Provide an LLMRouter instance."""
    return LLMRouter()
