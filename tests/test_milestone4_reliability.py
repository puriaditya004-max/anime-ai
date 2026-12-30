import io
import json
import urllib.error

import pytest

from anime_ai.ai.jobs import store as job_store
from anime_ai.ai.jobs.budget import api_call_budget
from anime_ai.ai.episode.planner import EpisodePlan, PlannedEpisode, PlannedScene
from anime_ai.ai.memory import store as memory_store
from anime_ai.ai.router.media import GeminiInteractionsProvider
from anime_ai.ai.router.adapters.gemini import GeminiAdapter
from anime_ai.ai.story.schema import StoryBible
from anime_ai.ai.storyboard.engine import StoryboardPlan, StoryboardShot
from anime_ai.workers import tasks
from anime_ai.api.v1 import jobs as jobs_api


def _create_job(tmp_path, monkeypatch, *, cap=4):
    from anime_ai.core.config import settings

    monkeypatch.setattr(settings, "storage_dir", str(tmp_path))
    monkeypatch.setattr(settings, "max_api_calls_per_run", cap)
    saved = memory_store.save_story_bible(StoryBible(title="Resume Story"))
    return job_store.create_job(saved["bible_id"], "full_pipeline")


def test_job_persists_progress_and_api_call_count(tmp_path, monkeypatch):
    job = _create_job(tmp_path, monkeypatch, cap=3)
    job_store.update_progress(job["job_id"], {
        "step": "images", "completed_steps": 2, "total_steps": 6,
        "shot_status": {"E01-S01-SH01": "completed"},
    })
    assert job_store.reserve_api_call(job["job_id"]) == 1
    assert job_store.reserve_api_call(job["job_id"]) == 2

    saved = job_store.get_job(job["job_id"])
    assert saved["progress"]["step"] == "images"
    assert saved["progress"]["shot_status"]["E01-S01-SH01"] == "completed"
    assert saved["api_call_count"] == 2
    assert saved["api_call_limit"] == 3


def test_job_api_call_cap_blocks_next_provider_request(tmp_path, monkeypatch):
    job = _create_job(tmp_path, monkeypatch, cap=1)
    requests = []

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return b'{"status":"completed"}'

    monkeypatch.setattr(urllib.request, "urlopen", lambda *args, **kwargs: requests.append(True) or Response())
    provider = GeminiInteractionsProvider("fake-key", "https://fake.test", max_retries=0)
    with api_call_budget(job["job_id"]):
        provider._call("fake-model", "prompt")
        with pytest.raises(job_store.APICallBudgetExceeded):
            provider._call("fake-model", "second prompt")
    assert requests == [True]
    assert job_store.get_job(job["job_id"])["api_call_count"] == 1


def test_media_provider_retries_transient_error_with_backoff_and_counts_each_try(tmp_path, monkeypatch):
    job = _create_job(tmp_path, monkeypatch, cap=4)
    calls = []
    delays = []

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return b'{"status":"completed"}'

    def fake_urlopen(request, timeout):
        calls.append(request)
        if len(calls) == 1:
            raise urllib.error.HTTPError(request.full_url, 503, "busy", {}, io.BytesIO(b"{}"))
        return Response()

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    provider = GeminiInteractionsProvider(
        "fake-key", "https://fake.test", max_retries=2, sleep=delays.append,
    )
    with api_call_budget(job["job_id"]):
        assert provider._call("fake-model", "prompt")["status"] == "completed"

    assert len(calls) == 2
    assert delays == [1]
    assert job_store.get_job(job["job_id"])["api_call_count"] == 2


def test_llm_retries_are_included_in_job_api_call_budget(tmp_path, monkeypatch):
    job = _create_job(tmp_path, monkeypatch, cap=4)

    class RetryableError(Exception):
        code = 503

    class Models:
        def __init__(self):
            self.calls = 0

        def generate_content(self, **kwargs):
            self.calls += 1
            if self.calls == 1:
                raise RetryableError("temporary")
            return {"ok": True}

    class Client:
        def __init__(self):
            self.models = Models()

    delays = []
    client = Client()
    adapter = GeminiAdapter(
        api_key="fake-key", model="fake-model", client=client,
        max_retries=1, sleep=delays.append,
    )
    with api_call_budget(job["job_id"]):
        assert adapter._call("prompt", config={"test": True}) == {"ok": True}
    assert client.models.calls == 2
    assert delays == [1]
    assert job_store.get_job(job["job_id"])["api_call_count"] == 2


def test_job_api_returns_progress_and_budget_fields(monkeypatch):
    expected = {
        "job_id": "job-1", "project_id": "project-1", "status": "running",
        "progress": {"step": "images", "shot_status": {"shot-1": "completed"}},
        "api_call_count": 7, "api_call_limit": 20,
    }
    monkeypatch.setattr(jobs_api.job_store, "get_job", lambda _id: expected)
    monkeypatch.setattr(jobs_api, "assert_project_access", lambda *_args: None)
    assert jobs_api.get_job("job-1", user_id="user-1") == expected


def test_image_stage_reuses_existing_shot_asset_without_generation(monkeypatch):
    shot = StoryboardShot(
        shot_id="E01-S01-SH01", episode_number=1, scene_number=1,
        action="A quiet establishing view.", duration_seconds=5,
    )
    storyboard = StoryboardPlan(story_title="Resume Story", shots=[shot])
    generated = []
    saved_batches = []
    existing = {"asset_id": "image-existing", "content": {
        "shot_id": shot.shot_id, "needs_review": False,
        "file_path": "assets/generated/existing.png", "mime_type": "image/png",
    }}

    monkeypatch.setattr(tasks, "_load_bible", lambda _id: StoryBible(title="Resume Story"))
    monkeypatch.setattr(tasks.memory_store, "get_story_bible", lambda _id: {"project_id": "p"})
    monkeypatch.setattr(tasks.memory_store, "list_generated_assets", lambda _project, **kwargs: (
        [{"asset_id": "image-existing"}] if kwargs.get("asset_type") == "shot_image" else []
    ))
    monkeypatch.setattr(tasks.memory_store, "get_generated_asset", lambda _asset_id: existing)
    monkeypatch.setattr(tasks, "read_media_asset", lambda _asset_id: (existing, b"existing-image"))
    monkeypatch.setattr(tasks, "generate_shot_image", lambda *args, **kwargs: generated.append(True))
    monkeypatch.setattr(tasks.memory_store, "save_generated_asset", lambda _bible, kind, content: (
        saved_batches.append((kind, content)) or {"asset_id": "batch"}
    ))

    result = tasks._generate_images("bible", storyboard)

    assert result["asset_id"] == "batch"
    assert generated == []
    assert saved_batches[0][1]["shot_image_asset_ids"] == ["image-existing"]


def test_video_stage_reuses_existing_shot_clip(monkeypatch):
    shot = StoryboardShot(
        shot_id="E01-S01-SH03", episode_number=1, scene_number=1,
        action="A quiet establishing view.", duration_seconds=5,
    )
    existing = {"asset_id": "video-existing", "content": {"shot_id": shot.shot_id}}
    saved = []
    monkeypatch.setattr(tasks, "_existing_media_assets", lambda _bible, kind: [existing] if kind == "shot_video" else [])
    monkeypatch.setattr(tasks, "generate_motion_clip", lambda *_args, **_kwargs: pytest.fail("existing clip must be reused"))
    monkeypatch.setattr(tasks.memory_store, "save_generated_asset", lambda _bible, kind, content: (
        saved.append((kind, content)) or {"asset_id": "video-batch"}
    ))

    tasks._generate_videos("bible-1", StoryboardPlan(story_title="Resume Story", shots=[shot]))

    assert saved[0][1]["shot_video_asset_ids"] == ["video-existing"]


def test_audio_stage_reuses_dialogue_music_and_sfx_assets(monkeypatch):
    bible = StoryBible(title="Resume Story", characters=[{"name": "Mira", "voice_profile": "Kore"}])
    shot = StoryboardShot(
        shot_id="E01-S01-SH04", episode_number=1, scene_number=1,
        characters=["Mira"], action="Mira stands in the rain.", emotion="sad",
        dialogue=["I will return."], dialogue_speakers=["Mira"], sound=["rain falling"],
    )
    assets = {
        "dialogue_audio": [{"asset_id": "dialogue-existing", "content": {
            "shot_id": shot.shot_id, "character": "Mira", "dialogue": "I will return.",
        }}],
        "music_audio": [{"asset_id": "music-existing", "content": {"shot_id": shot.shot_id}}],
        "sfx_audio": [{"asset_id": "sfx-existing", "content": {
            "shot_id": shot.shot_id, "prompt": "rain falling",
        }}],
    }
    saved = []
    monkeypatch.setattr(tasks, "_load_bible", lambda _id: bible)
    monkeypatch.setattr(tasks, "_existing_media_assets", lambda _bible, kind: assets[kind])
    monkeypatch.setattr(tasks, "synthesize_dialogue", lambda *_args, **_kwargs: pytest.fail("dialogue must be reused"))
    monkeypatch.setattr(tasks, "generate_scene_music", lambda *_args, **_kwargs: pytest.fail("music must be reused"))
    monkeypatch.setattr(tasks, "generate_sound_effect", lambda *_args, **_kwargs: pytest.fail("SFX must be reused"))
    monkeypatch.setattr(tasks.memory_store, "save_generated_asset", lambda _bible, kind, content: (
        saved.append((kind, content)) or {"asset_id": "audio-batch"}
    ))

    tasks._generate_audio("bible-1", StoryboardPlan(story_title="Resume Story", shots=[shot]))

    assert saved[0][1]["audio_asset_ids"] == [
        "dialogue-existing", "music-existing", "sfx-existing",
    ]


def test_full_pipeline_resumes_from_saved_storyboard_without_replanning(monkeypatch):
    storyboard = StoryboardPlan(story_title="Resume Story", shots=[StoryboardShot(
        shot_id="E01-S01-SH01", episode_number=1, scene_number=1,
        characters=["Mira"], action="Mira delivers a warning.", duration_seconds=5,
        dialogue=["Keep walking."], dialogue_speakers=["Mira"],
    )])
    storyboard_asset = {"asset_id": "storyboard-existing", "asset_type": "storyboard_plan", "content": storyboard.model_dump()}
    world_asset = {"asset_id": "world-existing", "asset_type": "world_bible", "content": {"title": "Resume Story", "setting": ""}}
    saved = []

    monkeypatch.setattr(tasks.memory_store, "get_story_bible", lambda _id: {
        "project_id": "project-1", "story_bible": {
            "title": "Resume Story", "characters": [{"name": "Mira", "voice_profile": "Charon"}],
        },
    })
    monkeypatch.setattr(tasks.memory_store, "list_generated_assets", lambda _project, **kwargs: (
        [{"asset_id": "storyboard-existing"}] if kwargs.get("asset_type") == "storyboard_plan"
        else [{"asset_id": "world-existing"}] if kwargs.get("asset_type") == "world_bible"
        else []
    ))
    monkeypatch.setattr(tasks.memory_store, "get_generated_asset", lambda asset_id: {
        "storyboard-existing": storyboard_asset, "world-existing": world_asset,
    }.get(asset_id))
    monkeypatch.setattr(tasks, "plan_episodes_with_ai", lambda *_args, **_kwargs: pytest.fail("saved storyboard should be reused"))
    monkeypatch.setattr(tasks, "build_storyboard_with_ai", lambda *_args, **_kwargs: pytest.fail("saved storyboard should be reused"))
    monkeypatch.setattr(tasks, "_generate_character_references", lambda *_args, **_kwargs: {"asset_id": "refs"})
    monkeypatch.setattr(tasks, "_generate_images", lambda *_args, **_kwargs: {"asset_id": "images"})
    monkeypatch.setattr(tasks, "_generate_videos", lambda *_args, **_kwargs: {"asset_id": "videos"})
    monkeypatch.setattr(tasks, "_generate_audio", lambda *_args, **_kwargs: {
        "asset_id": "audio", "content": {"dialogue_durations": [{
            "shot_id": "E01-S01-SH01", "line_index": 0, "character": "Mira",
            "dialogue": "Keep walking.", "duration_seconds": 1.37,
        }]},
    })
    monkeypatch.setattr(tasks, "_render_asset", lambda *_args, **_kwargs: {"asset_id": "render"})
    monkeypatch.setattr(tasks.job_store, "update_job", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(tasks.job_store, "update_progress", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(tasks.memory_store, "save_generated_asset", lambda _bible, kind, content: (
        saved.append((kind, content)) or {"asset_id": f"new-{kind}"}
    ))

    runner = tasks.run_production_pipeline.run
    result = runner("job-1", "bible-1")

    assert result["asset_id"] == "new-production_run"
    production = next(content for kind, content in saved if kind == "production_run")
    assert production["storyboard_asset_id"] == "storyboard-existing"
    assert production["render_asset_id"] == "render"
    lip_sync = next(content for kind, content in saved if kind == "lip_sync_plan")
    assert lip_sync["tracks"][0]["duration_source"] == "measured_audio"
    assert lip_sync["tracks"][0]["estimated_duration_seconds"] == pytest.approx(1.37)
    timeline = next(content for kind, content in saved if kind == "timeline_manifest")
    voice = next(cue for cue in timeline["audio_plan"]["cues"] if cue["category"] == "voice")
    assert voice["voice"] == "Charon"
    assert voice["duration_seconds"] == pytest.approx(1.37)
    assert timeline["subtitle_cues"][0]["end_seconds"] == pytest.approx(1.37)


def test_failed_image_task_marks_current_shot_failed(monkeypatch):
    shot = StoryboardShot(
        shot_id="E01-S01-SH02", episode_number=1, scene_number=1,
        action="A view through the window.",
    )
    storyboard = StoryboardPlan(story_title="Resume Story", shots=[shot])
    progress_updates = []
    monkeypatch.setattr(tasks, "_load_storyboard", lambda _id: ({}, storyboard))
    monkeypatch.setattr(tasks, "_generate_images", lambda *_args, **_kwargs: (_ for _ in ()).throw(RuntimeError("provider failed")))
    monkeypatch.setattr(tasks.job_store, "update_job", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(tasks.job_store, "get_job", lambda _id: {
        "progress": {"current_shot": shot.shot_id},
    })
    monkeypatch.setattr(tasks.job_store, "update_progress", lambda _job_id, data: progress_updates.append(data))

    with pytest.raises(RuntimeError, match="provider failed"):
        tasks.generate_shot_images.run("job-1", "bible-1", "storyboard-1")

    assert progress_updates[0]["shot_status"] == {shot.shot_id: "failed"}
    assert progress_updates[0]["current_shot"] == ""


def test_full_pipeline_saves_episode_checkpoint_before_storyboard(monkeypatch):
    bible = StoryBible(title="Resume Story")
    episodes = EpisodePlan(story_title="Resume Story", episodes=[PlannedEpisode(
        episode_number=1, title="Episode 1", scenes=[PlannedScene(
            scene_number=1, event_order=1, summary="A lantern lights the pier.", duration_seconds=5,
        )],
    )])
    storyboard = StoryboardPlan(story_title="Resume Story", shots=[StoryboardShot(
        shot_id="E01-S01-SH01", episode_number=1, scene_number=1,
        action="A lantern lights the pier.", duration_seconds=5,
    )])
    assets = {}
    kinds = []
    planner_calls = []

    def save_asset(_bible_id, kind, content):
        asset_id = f"asset-{len(assets) + 1}"
        value = {"asset_id": asset_id, "asset_type": kind, "content": content}
        assets[asset_id] = value
        kinds.append(kind)
        return value

    monkeypatch.setattr(tasks.memory_store, "get_story_bible", lambda _id: {"project_id": "project-1"})
    monkeypatch.setattr(tasks.memory_store, "list_generated_assets", lambda _project, **kwargs: [
        {"asset_id": item["asset_id"]} for item in assets.values()
        if item["asset_type"] == kwargs.get("asset_type")
    ])
    monkeypatch.setattr(tasks.memory_store, "get_generated_asset", lambda asset_id: assets.get(asset_id))
    monkeypatch.setattr(tasks.memory_store, "save_generated_asset", save_asset)
    monkeypatch.setattr(tasks, "_load_bible", lambda _id: bible)
    monkeypatch.setattr(tasks, "plan_episodes_with_ai", lambda *_args, **_kwargs: episodes)

    def plan_storyboard(episode_plan):
        assert any(kind == "episode_plan" for kind in kinds)
        planner_calls.append(episode_plan.story_title)
        return storyboard

    monkeypatch.setattr(tasks, "build_storyboard_with_ai", plan_storyboard)
    monkeypatch.setattr(tasks, "_generate_character_references", lambda *_args, **_kwargs: {"asset_id": "refs"})
    monkeypatch.setattr(tasks, "_generate_images", lambda *_args, **_kwargs: {"asset_id": "images"})
    monkeypatch.setattr(tasks, "_generate_videos", lambda *_args, **_kwargs: {"asset_id": "videos"})
    monkeypatch.setattr(tasks, "_generate_audio", lambda *_args, **_kwargs: {"asset_id": "audio"})
    monkeypatch.setattr(tasks, "_render_asset", lambda *_args, **_kwargs: {"asset_id": "render"})
    monkeypatch.setattr(tasks.job_store, "update_job", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(tasks.job_store, "update_progress", lambda *_args, **_kwargs: None)

    result = tasks.run_production_pipeline.run("job-2", "bible-1")

    assert result["asset_type"] == "production_run"
    assert kinds[:3] == ["episode_plan", "storyboard_plan", "world_bible"]
    assert planner_calls == ["Resume Story"]
