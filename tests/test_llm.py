from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from pydantic import BaseModel

from anime_ai.ai.router import LLMError
from anime_ai.ai.router.adapters.gemini import GeminiAdapter
from anime_ai.main import app


class Character(BaseModel):
    name: str
    role: str


class FakeAPIError(Exception):
    def __init__(self, code):
        super().__init__(f"error {code}")
        self.code = code


class FakeModels:
    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.calls = 0

    def generate_content(self, model, contents, config):
        self.calls += 1
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def make_adapter(outcomes):
    client = SimpleNamespace(models=FakeModels(outcomes))
    adapter = GeminiAdapter(
        api_key="x", model="test-model", client=client, sleep=lambda s: None
    )
    return adapter, client.models


def test_generate_text():
    adapter, _ = make_adapter([SimpleNamespace(text="Anime Japan ki animation hai.")])
    assert "Anime" in adapter.generate_text("hi")


def test_retry_on_429_then_success():
    adapter, models = make_adapter([FakeAPIError(429), SimpleNamespace(text="ok")])
    assert adapter.generate_text("hi") == "ok"
    assert models.calls == 2


def test_non_retryable_error_fails_fast():
    adapter, models = make_adapter([FakeAPIError(400)])
    with pytest.raises(LLMError):
        adapter.generate_text("hi")
    assert models.calls == 1


def test_structured_from_parsed():
    obj = Character(name="Ayan", role="hero")
    adapter, _ = make_adapter([SimpleNamespace(parsed=obj, text="")])
    assert adapter.generate_structured("x", Character).name == "Ayan"


def test_structured_falls_back_to_text_json():
    resp = SimpleNamespace(parsed=None, text='{"name": "Kai", "role": "villain"}')
    adapter, _ = make_adapter([resp])
    assert adapter.generate_structured("x", Character).role == "villain"


def test_structured_bad_json_raises():
    adapter, _ = make_adapter([SimpleNamespace(parsed=None, text='{"name": "Kai"')])
    with pytest.raises(LLMError):
        adapter.generate_structured("x", Character)


def test_missing_api_key_message():
    with pytest.raises(LLMError, match="GEMINI_API_KEY"):
        GeminiAdapter(api_key="", model="m")


def test_ping_endpoint(monkeypatch):
    from anime_ai.api.v1 import llm as llm_module

    adapter, _ = make_adapter([SimpleNamespace(text="Anime = Japanese animation.")])
    monkeypatch.setattr(llm_module, "get_llm", lambda: adapter)
    r = TestClient(app).post("/api/v1/llm/ping", json={"prompt": "hi"})
    assert r.status_code == 200
    assert r.json()["provider"] == "gemini"
    assert "Anime" in r.json()["response"]