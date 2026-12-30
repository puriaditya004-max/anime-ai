"""Model-agnostic media contracts and a Gemini Interactions API adapter."""
from __future__ import annotations

import base64
import json
import math
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Callable, Protocol

from anime_ai.core.config import settings


class MediaGenerationError(RuntimeError):
    """A provider could not produce or return the requested media."""


@dataclass
class GeneratedMedia:
    data: bytes
    mime_type: str
    provider: str
    model: str
    text: str | None = None


class MediaProvider(Protocol):
    def generate_image(self, prompt: str, references: list[tuple[bytes, str]] | None = None) -> GeneratedMedia: ...
    def generate_video(self, prompt: str, duration_seconds: int, references: list[tuple[bytes, str]] | None = None) -> GeneratedMedia: ...
    def synthesize_voice(self, text: str, voice: str, style: str = "") -> GeneratedMedia: ...
    def generate_music(self, prompt: str, duration_seconds: int | None = None) -> GeneratedMedia: ...
    def understand_image(
        self, data: bytes, mime_type: str, prompt: str,
        references: list[tuple[bytes, str]] | None = None,
    ) -> str: ...


class GeminiEmbeddingProvider:
    """Gemini text embedding adapter using the documented embedContent REST API."""

    RETRYABLE_CODES = {429, 500, 502, 503, 504}

    def __init__(
        self, api_key: str, model: str = "gemini-embedding-2", timeout: int = 30,
        max_retries: int = 3, sleep: Callable[[float], None] = time.sleep,
    ):
        if not api_key:
            raise MediaGenerationError("GEMINI_API_KEY is required for vector memory search.")
        self.api_key = api_key
        self.model = model.removeprefix("models/")
        self.timeout = timeout
        self.max_retries = max(0, max_retries)
        self._sleep = sleep

    def embed(self, text: str, *, task: str) -> list[float]:
        if task not in {"query", "document"}:
            raise ValueError("Embedding task must be query or document.")
        body = {
            "model": f"models/{self.model}",
            "content": {"parts": [{"text": text}]},
        }
        request = urllib.request.Request(
            f"{settings.gemini_api_base.rstrip('/')}/models/{self.model}:embedContent",
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json", "x-goog-api-key": self.api_key},
            method="POST",
        )
        from anime_ai.ai.jobs.budget import reserve_provider_call

        payload = None
        for attempt in range(self.max_retries + 1):
            reserve_provider_call()
            try:
                with urllib.request.urlopen(request, timeout=self.timeout) as response:
                    payload = json.loads(response.read().decode("utf-8"))
                break
            except urllib.error.HTTPError as exc:
                if exc.code in self.RETRYABLE_CODES and attempt < self.max_retries:
                    self._sleep(2**attempt)
                    continue
                raise MediaGenerationError(f"Gemini embedding request failed with HTTP {exc.code}.") from None
            except (urllib.error.URLError, TimeoutError) as exc:
                if attempt < self.max_retries:
                    self._sleep(2**attempt)
                    continue
                raise MediaGenerationError(f"Gemini embedding request failed: {type(exc).__name__}.") from None
            except json.JSONDecodeError as exc:
                raise MediaGenerationError(f"Gemini embedding returned invalid JSON: {type(exc).__name__}.") from None
        if payload is None:
            raise MediaGenerationError("Gemini embedding request produced no response.")
        try:
            vector = payload["embeddings"][0]["values"]
            values = [float(value) for value in vector]
        except (KeyError, IndexError, TypeError, ValueError):
            raise MediaGenerationError("Gemini returned an invalid embedding response.") from None
        if not values or any(not math.isfinite(value) for value in values):
            raise MediaGenerationError("Gemini returned an invalid embedding vector.")
        return values


class GeminiInteractionsProvider:
    """Calls Gemini's REST Interactions endpoint without exposing API keys."""

    name = "gemini"

    RETRYABLE_CODES = {429, 500, 502, 503, 504}

    def __init__(
        self, api_key: str, base_url: str, timeout: int = 300,
        max_retries: int = 3, sleep: Callable[[float], None] = time.sleep,
    ):
        if not api_key:
            raise MediaGenerationError("GEMINI_API_KEY is required for media generation.")
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.max_retries = max(0, max_retries)
        self._sleep = sleep

    def _call(self, model: str, input_data: Any, *, response_format=None, generation_config=None) -> dict:
        body: dict[str, Any] = {"model": model, "input": input_data}
        if response_format:
            body["response_format"] = response_format
        if generation_config:
            body["generation_config"] = generation_config
        request = urllib.request.Request(
            f"{self.base_url}/interactions",
            data=json.dumps(body).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "x-goog-api-key": self.api_key,
                "Api-Revision": "2026-05-20",
            },
            method="POST",
        )
        from anime_ai.ai.jobs.budget import reserve_provider_call

        payload = None
        for attempt in range(self.max_retries + 1):
            reserve_provider_call()
            try:
                with urllib.request.urlopen(request, timeout=self.timeout) as response:
                    payload = json.loads(response.read().decode("utf-8"))
                break
            except urllib.error.HTTPError as exc:
                if exc.code in self.RETRYABLE_CODES and attempt < self.max_retries:
                    self._sleep(2**attempt)
                    continue
                try:
                    detail = json.loads(exc.read().decode("utf-8")).get("error", {}).get("message", "")
                except Exception:
                    detail = ""
                raise MediaGenerationError(
                    f"Gemini request failed with HTTP {exc.code}: {detail or 'provider error'}"
                ) from None
            except (urllib.error.URLError, TimeoutError) as exc:
                if attempt < self.max_retries:
                    self._sleep(2**attempt)
                    continue
                raise MediaGenerationError(f"Gemini request failed: {type(exc).__name__}") from None
            except json.JSONDecodeError as exc:
                raise MediaGenerationError(f"Gemini returned invalid JSON: {type(exc).__name__}") from None
        if payload is None:
            raise MediaGenerationError("Gemini request produced no response.")
        if payload.get("status") == "failed":
            raise MediaGenerationError("Gemini interaction failed.")
        return payload

    @staticmethod
    def _blocks(payload: dict) -> list[dict]:
        blocks: list[dict] = []
        for step in payload.get("steps", []):
            if step.get("type") == "model_output":
                blocks.extend(item for item in step.get("content", []) if isinstance(item, dict))
        return blocks

    def _media(self, payload: dict, kind: str, model: str) -> GeneratedMedia:
        for block in reversed(self._blocks(payload)):
            if block.get("type") == kind and block.get("data"):
                try:
                    data = base64.b64decode(block["data"], validate=True)
                except (ValueError, TypeError):
                    raise MediaGenerationError("Provider returned invalid base64 media.") from None
                return GeneratedMedia(
                    data=data,
                    mime_type=block.get("mime_type", f"{kind}/octet-stream"),
                    provider=self.name,
                    model=model,
                    text=payload.get("output_text"),
                )
        raise MediaGenerationError(f"Provider response did not contain {kind} output.")

    def _text(self, payload: dict) -> str:
        text = payload.get("output_text")
        if text:
            return str(text)
        parts = [str(block.get("text", "")) for block in self._blocks(payload) if block.get("type") == "text"]
        result = "\n".join(part for part in parts if part).strip()
        if not result:
            raise MediaGenerationError("Provider returned no text output.")
        return result

    @staticmethod
    def _media_inputs(prompt: str, references: list[tuple[bytes, str]] | None) -> list[dict]:
        parts: list[dict] = [{"type": "text", "text": prompt}]
        for data, mime_type in (references or [])[:6]:
            parts.append({
                "type": "image",
                "mime_type": mime_type,
                "data": base64.b64encode(data).decode("ascii"),
            })
        return parts

    def generate_image(self, prompt: str, references: list[tuple[bytes, str]] | None = None) -> GeneratedMedia:
        payload = self._call(
            settings.image_model,
            self._media_inputs(prompt, references),
            response_format={"type": "image"},
        )
        return self._media(payload, "image", settings.image_model)

    def generate_video(
        self, prompt: str, duration_seconds: int,
        references: list[tuple[bytes, str]] | None = None,
    ) -> GeneratedMedia:
        duration = max(3, min(15, int(duration_seconds)))
        payload = self._call(
            settings.video_model,
            self._media_inputs(prompt, references),
            response_format={"type": "video", "duration": f"{duration}s", "aspect_ratio": "16:9"},
        )
        return self._media(payload, "video", settings.video_model)

    def synthesize_voice(self, text: str, voice: str = "Kore", style: str = "") -> GeneratedMedia:
        if not text.strip():
            raise MediaGenerationError("Dialogue text is empty.")
        turn = {"type": "text", "text": text}
        if style.strip():
            turn["annotations"] = [{"type": "speech_metadata", "style": style.strip()}]
        payload = self._call(
            settings.voice_model,
            [{"type": "user_input", "content": [turn]}],
            response_format={"type": "audio"},
            generation_config={"speech_config": [{"voice": voice or "Kore"}]},
        )
        return self._media(payload, "audio", settings.voice_model)

    def generate_music(self, prompt: str, duration_seconds: int | None = None) -> GeneratedMedia:
        duration_note = f" Aim for about {max(15, min(180, duration_seconds))} seconds." if duration_seconds else ""
        safe_prompt = (
            "Create original instrumental background music for an anime scene. "
            "Do not quote, imitate, or reuse any existing song, melody, artist, or soundtrack. "
            + prompt.strip() + duration_note
        )
        payload = self._call(settings.music_model, safe_prompt, response_format={"type": "audio"})
        return self._media(payload, "audio", settings.music_model)

    def understand_image(
        self, data: bytes, mime_type: str, prompt: str,
        references: list[tuple[bytes, str]] | None = None,
    ) -> str:
        parts: list[dict[str, Any]] = [{"type": "text", "text": prompt}]
        for reference, reference_mime in (references or [])[:4]:
            parts.append({
                "type": "image", "mime_type": reference_mime,
                "data": base64.b64encode(reference).decode("ascii"),
            })
        parts.append({
            "type": "image", "mime_type": mime_type,
            "data": base64.b64encode(data).decode("ascii"),
        })
        payload = self._call(
            settings.gemini_model,
            parts,
        )
        return self._text(payload)


@lru_cache(maxsize=1)
def get_media_provider() -> GeminiInteractionsProvider:
    return GeminiInteractionsProvider(
        api_key=settings.gemini_api_key,
        base_url=settings.gemini_api_base,
        timeout=settings.media_timeout_seconds,
    )
