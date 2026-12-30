import time
from typing import Callable, TypeVar

from pydantic import BaseModel, ValidationError

from anime_ai.ai.router.base import LLMAdapter, LLMError

T = TypeVar("T", bound=BaseModel)

RETRYABLE_CODES = {429, 500, 503, 504}


class GeminiAdapter(LLMAdapter):
    name = "gemini"

    def __init__(
        self,
        api_key: str,
        model: str,
        client=None,
        max_retries: int = 3,
        sleep: Callable[[float], None] = time.sleep,
    ):
        if client is None:
            if not api_key:
                raise LLMError(
                    "GEMINI_API_KEY set nahi hai. .env file me key daalo "
                    "(Google AI Studio se API key banao)."
                )
            from google import genai

            client = genai.Client(api_key=api_key)

        self.client = client
        self.model = model
        self.max_retries = max_retries
        self._sleep = sleep

    # ---------- internal ----------
    def _config(self, *, system, temperature, schema=None):
        from google.genai import types

        kwargs = {"temperature": temperature}
        if system:
            kwargs["system_instruction"] = system
        if schema is not None:
            kwargs["response_mime_type"] = "application/json"
            kwargs["response_schema"] = schema
        return types.GenerateContentConfig(**kwargs)

    def _call(self, prompt: str, config):
        from anime_ai.ai.jobs.budget import reserve_provider_call

        last_error = None
        for attempt in range(self.max_retries + 1):
            reserve_provider_call()
            try:
                return self.client.models.generate_content(
                    model=self.model, contents=prompt, config=config
                )
            except Exception as e:  # SDK errors ka .code hota hai
                last_error = e
                code = getattr(e, "code", None)
                if code in RETRYABLE_CODES and attempt < self.max_retries:
                    self._sleep(2**attempt)
                    continue
                break
        raise LLMError(f"Gemini call fail hui ({self.model}): {last_error}")

    # ---------- public ----------
    def generate_text(
        self, prompt: str, *, system: str | None = None, temperature: float = 0.7
    ) -> str:
        resp = self._call(prompt, self._config(system=system, temperature=temperature))
        text = getattr(resp, "text", None)
        if not text:
            raise LLMError("Gemini ne khaali response diya.")
        return text

    def generate_structured(
        self,
        prompt: str,
        schema: type[T],
        *,
        system: str | None = None,
        temperature: float = 0.2,
    ) -> T:
        resp = self._call(
            prompt, self._config(system=system, temperature=temperature, schema=schema)
        )
        parsed = getattr(resp, "parsed", None)
        if isinstance(parsed, schema):
            return parsed

        text = getattr(resp, "text", None) or ""
        try:
            return schema.model_validate_json(text)
        except ValidationError as e:
            raise LLMError(
                "Gemini ka JSON schema se match nahi hua "
                f"(shayad output beech me kat gaya): {str(e)[:300]}"
            )
