from functools import lru_cache

from anime_ai.ai.router.base import LLMAdapter, LLMError
from anime_ai.core.config import settings


@lru_cache(maxsize=1)
def get_llm() -> LLMAdapter:
    """Settings ke hisaab se sahi LLM adapter deta hai. Naya provider yahin add hoga."""
    provider = settings.llm_provider.lower()

    if provider == "gemini":
        from anime_ai.ai.router.adapters.gemini import GeminiAdapter

        return GeminiAdapter(api_key=settings.gemini_api_key, model=settings.gemini_model)

    raise LLMError(f"LLM provider '{provider}' abhi supported nahi hai.")