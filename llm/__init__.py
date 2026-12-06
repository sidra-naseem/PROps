from .base import LLM, LLMError


def get_llm(settings) -> LLM:
    if settings.llm_mode == "mock":
        from .mock import MockLLM
        return MockLLM(bad_first=settings.mock_bad_first)
    from .ollama import OllamaLLM
    return OllamaLLM(settings)


__all__ = ["LLM", "LLMError", "get_llm"]
