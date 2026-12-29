from abc import ABC, abstractmethod
from typing import TypeVar

from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)


class LLMError(Exception):
    """LLM call me kuch bhi galat hua to yahi error aayega."""


class LLMAdapter(ABC):
    """Har LLM provider (Gemini, Claude, OpenAI, Ollama) isi interface ko follow karega."""

    name: str = "base"
    model: str = ""

    @abstractmethod
    def generate_text(
        self, prompt: str, *, system: str | None = None, temperature: float = 0.7
    ) -> str: ...

    @abstractmethod
    def generate_structured(
        self,
        prompt: str,
        schema: type[T],
        *,
        system: str | None = None,
        temperature: float = 0.2,
    ) -> T: ...