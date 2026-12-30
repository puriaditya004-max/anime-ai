import json
import urllib.request
from types import SimpleNamespace

import pytest

from anime_ai.ai.character.engine import build_reference_pack
from anime_ai.ai.critic.media import critique_shot
from anime_ai.ai.image.engine import shot_image_prompt
from anime_ai.ai.memory import retrieval
from anime_ai.ai.memory import store
from anime_ai.ai.router import media as media_router
from anime_ai.ai.story.schema import Character, Location, StoryBible
from anime_ai.ai.storyboard.engine import StoryboardShot
from anime_ai.ai.world.schema import world_from_story
from anime_ai.ai.world.engine import world_context_for_shot
from anime_ai.ai.storyboard.engine import StoryboardPlan
from anime_ai.workers import tasks


def _bible(**updates):
    data = {
        "title": "Moon Harbor",
        "characters": [
            {"name": "Mira", "appearance": "short silver hair", "voice_profile": "Kore"},
            {"name": "Ren", "appearance": "green coat"},
        ],
        "locations": [
            {"name": "Old Pier", "description": "wooden pier under a blue moon", "climate": "cold sea mist"}
        ],
        "world_rules": ["The moon tide rises only at night."],
    }
    data.update(updates)
    return StoryBible.model_validate(data)


def test_character_ids_are_stable_and_preserve_existing_ids():
    first = _bible()
    second = _bible()
    assert first.characters[0].character_id == second.characters[0].character_id
    assert first.characters[0].character_id
    assert first.characters[0].character_id != first.characters[1].character_id

    explicit = _bible(characters=[{"name": "Mira", "character_id": "char-existing-7"}])
    assert explicit.characters[0].character_id == "char-existing-7"


def test_character_reference_pack_exposes_stable_character_id():
    bible = _bible()
    pack = build_reference_pack(bible, "Mira")
    assert pack.character_id == bible.characters[0].character_id


def test_shot_image_prompt_carries_world_and_prior_episode_memory():
    shot = StoryboardShot(
        shot_id="E02-S01-SH01", episode_number=2, scene_number=1,
        characters=["Mira"], location="Old Pier", action="Mira waits for the tide.",
    )
    world = world_from_story(_bible())
    context = world_context_for_shot(world, shot, [{
        "shot_id": "E01-S09-SH02", "action": "Mira left the silver key here.",
        "location": "Old Pier", "characters": ["Mira"],
    }])
    prompt = shot_image_prompt(shot, world_context=context)
    assert "wooden pier under a blue moon" in prompt
    assert "moon tide rises only at night" in prompt
    assert "silver key" in prompt


def test_critic_sends_reference_images_to_visual_provider(monkeypatch):
    shot = StoryboardShot(
        shot_id="E01-S01-SH01", episode_number=1, scene_number=1,
        characters=["Mira"], location="Old Pier", action="Mira turns around.",
    )
    reference = (b"reference-image", "image/png")
    calls = []

    class Provider:
        def understand_image(self, data, mime_type, prompt, references=None):
            calls.append((data, references, prompt))
            return json.dumps({
                "character_identity": 0.95, "face": 0.9, "clothing": 0.9,
                "pose": 0.9, "action": 0.9, "style": 0.9,
                "background": 0.9, "lighting": 0.9, "camera": 0.9, "continuity": 0.9,
                "issues": [],
            })

    monkeypatch.setattr("anime_ai.ai.critic.media.get_media_provider", lambda: Provider())
    report = critique_shot(
        shot, b"generated-shot", references=[reference],
        world_context="Prior episode: the silver key is at Old Pier.",
    )
    assert report.passed
    assert calls[0][1] == [reference]
    assert "silver key" in calls[0][2]


class _FakeEmbedder:
    model = "fake-vectors-v1"

    def __init__(self, vectors):
        self.vectors = vectors
        self.calls = []

    def embed(self, text, *, task):
        self.calls.append((text, task))
        return self.vectors[text]


def test_vector_memory_retriever_ranks_by_cosine_and_caches_documents(monkeypatch):
    items = [
        {"entity_id": "a", "entity_type": "character", "name": "Mira", "content": {"appearance": "silver hair"}},
        {"entity_id": "b", "entity_type": "location", "name": "Old Pier", "content": {"description": "sea fog"}},
    ]
    monkeypatch.setattr(retrieval.store, "list_project_memory", lambda _project: items)
    saved = {}
    monkeypatch.setattr(retrieval.store, "get_memory_vector", lambda entity_id, model: saved.get(entity_id))
    monkeypatch.setattr(retrieval.store, "save_memory_vector", lambda entity_id, model, vector: saved.__setitem__(entity_id, vector))
    doc_mira = "title: Mira | text: {\"appearance\": \"silver hair\"}"
    doc_pier = "title: Old Pier | text: {\"description\": \"sea fog\"}"
    query = "task: search result | query: silver-haired protagonist"
    provider = _FakeEmbedder({doc_mira: [1.0, 0.0], doc_pier: [0.0, 1.0], query: [0.9, 0.1]})

    retriever = retrieval.VectorMemoryRetriever(provider)
    found = retriever.search("project-1", "silver-haired protagonist")
    assert found[0]["entity_id"] == "a"
    assert found[0]["relevance_score"] > found[1]["relevance_score"]
    assert saved == {"a": [1.0, 0.0], "b": [0.0, 1.0]}


def test_keyword_search_is_used_if_vector_provider_fails(monkeypatch):
    monkeypatch.setattr(retrieval.store, "list_project_memory", lambda _project: [
        {"entity_id": "a", "entity_type": "character", "name": "Mira", "content": {"appearance": "silver hair"}}
    ])

    class BrokenEmbedder:
        model = "broken"

        def embed(self, text, *, task):
            raise RuntimeError("offline")

    results = retrieval.search_project_memory("project-1", "silver hair", retriever=retrieval.VectorMemoryRetriever(BrokenEmbedder()))
    assert len(results) == 1
    assert results[0]["name"] == "Mira"


def test_gemini_embedding_adapter_uses_verified_model_and_rest_shape(monkeypatch):
    captured = {}

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return b'{"embeddings":[{"values":[0.1,0.2]}]}'

    def fake_urlopen(request, timeout):
        captured["url"] = request.full_url
        captured["headers"] = dict(request.header_items())
        captured["body"] = json.loads(request.data)
        return Response()

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    provider = media_router.GeminiEmbeddingProvider(api_key="fake-key")
    assert provider.embed("title: Mira | text: silver hair", task="document") == [0.1, 0.2]
    assert captured["url"].endswith("/models/gemini-embedding-2:embedContent")
    assert captured["body"]["model"] == "models/gemini-embedding-2"
    assert captured["body"]["content"]["parts"][0]["text"] == "title: Mira | text: silver hair"


def test_sqlite_memory_vector_store_updates_vector_by_model(tmp_path, monkeypatch):
    from anime_ai.core.config import settings

    monkeypatch.setattr(settings, "storage_dir", str(tmp_path))
    bible = StoryBible(title="Vectors", characters=[Character(name="Mira")])
    saved = store.save_story_bible(bible)
    entity = store.list_project_memory(saved["project_id"])[0]
    store.save_memory_vector(entity["entity_id"], "model-a", [1.0, 0.0])
    assert store.get_memory_vector(entity["entity_id"], "model-a") == [1.0, 0.0]
    assert store.get_memory_vector(entity["entity_id"], "model-b") is None
    store.save_memory_vector(entity["entity_id"], "model-b", [0.0, 1.0])
    assert store.get_memory_vector(entity["entity_id"], "model-b") == [0.0, 1.0]
    assert store.get_memory_vector(entity["entity_id"], "model-a") is None


def test_image_worker_selects_pose_reference_and_sends_world_context(monkeypatch):
    bible = _bible()
    character = bible.characters[0]
    shot = StoryboardShot(
        shot_id="E02-S01-SH01", episode_number=2, scene_number=1,
        characters=["Mira"], location="Old Pier", action="Mira runs toward the lantern.",
    )
    storyboard = StoryboardPlan(story_title=bible.title, shots=[shot])
    references = {
        "ref-front": {"character_id": character.character_id, "character_name": "Mira", "view": "front"},
        "ref-running": {"character_id": character.character_id, "character_name": "Mira", "view": "running"},
    }
    world = world_from_story(bible)
    world_rows = [{"asset_id": "world-1"}]
    requested = []

    monkeypatch.setattr(tasks, "_load_bible", lambda _id: bible)
    monkeypatch.setattr(tasks.memory_store, "get_story_bible", lambda _id: {"project_id": "p"})
    monkeypatch.setattr(tasks.memory_store, "list_generated_assets", lambda _project, **kwargs: (
        [{"asset_id": key} for key in references]
        if kwargs.get("asset_type") == "character_reference_image"
        else world_rows if kwargs.get("asset_type") == "world_bible" else []
    ))
    monkeypatch.setattr(tasks.memory_store, "get_generated_asset", lambda asset_id: (
        {"asset_id": asset_id, "content": references[asset_id]} if asset_id in references
        else {"asset_id": "world-1", "content": world.model_dump()} if asset_id == "world-1"
        else None
    ))
    monkeypatch.setattr(tasks, "read_media_asset", lambda asset_id: ({}, asset_id.encode("ascii")))

    monkeypatch.setattr(tasks, "_generate_background_and_props", lambda _bible_id: [])

    def fake_generate(current, *, references, identity_notes, prompt_override, world_context, style):
        requested.append({"refs": references, "identity": identity_notes, "world": world_context})
        return SimpleNamespace(data=b"generated", mime_type="image/png", provider="fake", model="fake"), "fake prompt"

    monkeypatch.setattr(tasks, "generate_shot_image", fake_generate)
    monkeypatch.setattr(tasks, "critique_shot", lambda *args, **kwargs: SimpleNamespace(
        passed=True, model_dump=lambda: {"passed": True},
    ))
    monkeypatch.setattr(tasks, "save_media_asset", lambda *args, **kwargs: {"asset_id": "image-1"})
    monkeypatch.setattr(tasks, "record_generation", lambda *args, **kwargs: None)
    monkeypatch.setattr(tasks.memory_store, "save_generated_asset", lambda *args, **kwargs: {"asset_id": "batch-1"})

    tasks._generate_images("bible-1", storyboard)

    assert [data for data, _mime in requested[0]["refs"]] == [b"ref-running", b"ref-front"]
    assert character.character_id in requested[0]["identity"][0]
    assert "moon tide rises only at night" in requested[0]["world"]

