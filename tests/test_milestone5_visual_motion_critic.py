import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from anime_ai.ai.character.engine import build_reference_pack
from anime_ai.ai.critic import video as video_critic
from anime_ai.ai.critic.media import CriticScore, critique_shot
from anime_ai.ai.image import engine as image_engine
from anime_ai.ai.image.planner import build_image_plan
from anime_ai.ai.motion.engine import motion_prompt
from anime_ai.ai.motion.planner import build_motion_plan
from anime_ai.ai.production.plans import build_timeline
from anime_ai.ai.story.schema import Character, Location, StoryBible, StoryObject
from anime_ai.ai.storyboard.engine import StoryboardPlan, StoryboardShot
from anime_ai.api.v1 import media as media_api
from anime_ai.main import app
from anime_ai.workers import tasks
from fastapi.testclient import TestClient


def _source():
    return StoryBible(
        title="Lantern Harbor",
        setting="A misty coastal town under a blue moon.",
        characters=[Character(name="Mira", appearance="short silver hair and a red scarf")],
        locations=[Location(name="Old Pier", description="weathered wooden boards", climate="sea mist")],
        objects=[StoryObject(name="Silver Key", description="an old silver key with a blue stone")],
    )


def _shot():
    return StoryboardShot(
        shot_id="E01-S01-SH01", episode_number=1, scene_number=1,
        characters=["Mira"], location="Old Pier", objects=["Silver Key"],
        action="Mira lifts the Silver Key while rain blows across the pier.",
        emotion="worried", camera="slow tracking push-in", lighting="blue moonlight",
        sound=["rain", "wind"], duration_seconds=6,
    )


def test_visual_plan_covers_shots_characters_backgrounds_and_props_with_one_style():
    plan = build_image_plan(
        StoryboardPlan(story_title="Lantern Harbor", shots=[_shot()]),
        bible=_source(), style="ink wash with muted teal",
    )

    kinds = {item.asset_kind for item in plan.prompts}
    assert {"shot", "character_reference", "background", "prop"} <= kinds
    assert all("ink wash with muted teal" in item.prompt for item in plan.prompts)
    assert any(item.entity_name == "Silver Key" and item.asset_kind == "prop" for item in plan.prompts)


def test_character_background_and_prop_generators_use_same_style(monkeypatch):
    prompts = []

    class Provider:
        def generate_image(self, prompt, references=None):
            prompts.append(prompt)
            return image_engine.GeneratedMedia(b"image", "image/png", "fake", "fake-model")

    monkeypatch.setattr(image_engine, "get_media_provider", lambda: Provider())
    bible = _source()
    image_engine.generate_character_reference(bible, "Mira", "angry", style="ink wash")
    image_engine.generate_background_image(bible.locations[0], style="ink wash")
    image_engine.generate_prop_image(bible.objects[0], style="ink wash")
    assert len(prompts) == 3
    assert all("ink wash" in prompt for prompt in prompts)


def test_motion_plan_and_prompt_include_character_camera_and_environment_motion():
    shot = _shot()
    plan = build_motion_plan(StoryboardPlan(story_title="Lantern Harbor", shots=[shot]))
    motion = plan.shots[0]
    prompt = motion_prompt(shot, style="ink wash")

    assert motion.character_motion
    assert motion.camera_motion == "slow tracking push-in"
    assert any("rain" in cue for cue in motion.environment_motion)
    assert any("wind" in cue for cue in motion.environment_motion)
    assert "slow tracking push-in" in prompt
    assert "wind" in prompt and "rain" in prompt and "ink wash" in prompt


def test_image_critic_scores_every_blueprint_section_15_item(monkeypatch):
    fields = {
        "character_identity": 0.95, "face": 0.9, "clothing": 0.9,
        "pose": 0.9, "action": 0.9, "background": 0.9, "objects": 0.9,
        "lighting": 0.9, "camera": 0.9, "continuity": 0.9, "style": 0.9,
        "issues": [],
    }

    class Provider:
        def understand_image(self, data, mime_type, prompt, references=None):
            return json.dumps(fields)

    monkeypatch.setattr("anime_ai.ai.critic.media.get_media_provider", lambda: Provider())
    report = critique_shot(
        _shot(), b"shot-frame", references=[(b"character-ref", "image/png")],
        world_context="World memory", style="ink wash",
    )

    for item in (
        "character_identity", "face", "clothing", "pose", "action", "background",
        "objects", "lighting", "camera", "continuity", "style",
    ):
        assert report.checks[item] >= 0.9
    assert report.passed


def test_scenery_critic_reviews_background_lighting_and_camera_without_character_requirements(monkeypatch):
    shot = _shot().model_copy(update={"characters": [], "location": "", "objects": []})

    class Provider:
        def understand_image(self, *_args, **_kwargs):
            return json.dumps({
                "action": 0.9, "background": 0.9, "lighting": 0.9,
                "camera": 0.9, "continuity": 0.9, "style": 0.9, "issues": [],
            })

    monkeypatch.setattr("anime_ai.ai.critic.media.get_media_provider", lambda: Provider())
    report = critique_shot(shot, b"scenery-frame", style="ink wash")

    assert report.passed
    assert "background" in report.checks and "camera" in report.checks
    assert "face" not in report.checks and "character_identity" not in report.checks


def test_video_critic_samples_and_reviews_each_frame(monkeypatch):
    frames = [b"frame-1", b"frame-2", b"frame-3"]
    calls = []
    monkeypatch.setattr(video_critic, "sample_video_frames", lambda *_args, **_kwargs: frames)
    monkeypatch.setattr(video_critic, "critique_shot", lambda shot, image, *_args, **_kwargs: (
        calls.append(image) or CriticScore(
            shot_id=shot.shot_id, passed=True, score=0.95,
            checks={"face": 0.9, "continuity": 1.0}, issues=[],
        )
    ))

    report = video_critic.critique_video_clip(
        _shot(), b"video", "video/mp4", references=[(b"reference", "image/png")],
        world_context="Prior shot continuity", style="ink wash",
    )

    assert calls == frames
    assert report.frame_count == 3
    assert report.passed
    assert report.checks["continuity"] == 1.0


def test_video_critic_fails_closed_when_frame_sampling_fails(monkeypatch):
    monkeypatch.setattr(video_critic, "sample_video_frames", lambda *_args, **_kwargs: [])
    report = video_critic.critique_video_clip(_shot(), b"video")
    assert report.passed is False
    assert report.frame_count == 0
    assert report.checks["video_sampling"] == 0.0


def test_ffmpeg_frame_sampler_extracts_evenly_spaced_frames(monkeypatch):
    timestamps = []

    def fake_run(args, **_kwargs):
        timestamps.append(args[args.index("-ss") + 1])
        Path(args[-1]).write_bytes(f"frame-{len(timestamps)}".encode())
        return SimpleNamespace(returncode=0, stderr="")

    monkeypatch.setattr(video_critic.shutil, "which", lambda _binary: "ffmpeg.exe")
    monkeypatch.setattr(video_critic.subprocess, "run", fake_run)

    frames = video_critic.sample_video_frames(
        b"fake video container", "video/mp4", 6, sample_count=3,
    )

    assert timestamps == ["1.500", "3.000", "4.500"]
    assert frames == [b"frame-1", b"frame-2", b"frame-3"]


def test_video_stage_retries_and_marks_final_failed_clip_for_review(monkeypatch):
    calls = []
    saved = []
    statuses = []
    monkeypatch.setattr(tasks, "_existing_media_assets", lambda *_args: [])
    monkeypatch.setattr(tasks, "_load_image_reference", lambda *_args: (b"image", "image/png"))
    monkeypatch.setattr(tasks, "_world_context_for_shot_image", lambda *_args: "world memory")
    monkeypatch.setattr(tasks, "generate_motion_clip", lambda shot, **kwargs: (
        calls.append(kwargs) or SimpleNamespace(
            data=b"video", mime_type="video/mp4", provider="fake", model="fake-video",
        ), "fake motion prompt",
    ))
    monkeypatch.setattr(tasks, "critique_video_clip", lambda shot, *_args, **_kwargs: CriticScore(
        shot_id=shot.shot_id, passed=False, score=0.4,
        checks={"camera": 0.4}, issues=["camera motion mismatch"], frame_count=3,
    ))
    monkeypatch.setattr(tasks, "save_media_asset", lambda _bible, kind, _data, _mime, content: (
        saved.append((kind, content)) or {"asset_id": "video-1"}
    ))
    monkeypatch.setattr(tasks, "record_generation", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(tasks, "_shot_status", lambda _job, _stage, shot_id, status, *_: statuses.append((shot_id, status)))
    monkeypatch.setattr(tasks.memory_store, "save_generated_asset", lambda *_args: {"asset_id": "batch"})

    result = tasks._generate_videos("bible", StoryboardPlan(story_title="Lantern Harbor", shots=[_shot()]))

    assert result["asset_id"] == "batch"
    assert len(calls) == 3
    assert calls[0]["style"] == tasks.settings.visual_style
    assert calls[0]["world_context"] == "world memory"
    assert "camera motion mismatch" in calls[-1]["correction_notes"]
    assert saved[0][0] == "shot_video"
    assert saved[0][1]["needs_review"] is True
    assert saved[0][1]["review_status"] == "needs_review"
    assert statuses[-1] == (_shot().shot_id, "needs_review")


def test_background_and_prop_assets_are_generated_with_shared_style(monkeypatch):
    generated = []
    saved = []
    monkeypatch.setattr(tasks, "_load_bible", lambda _bible_id: _source())
    monkeypatch.setattr(tasks, "_existing_media_assets", lambda *_args: [])
    monkeypatch.setattr(tasks, "generate_background_image", lambda location, *, style: (
        generated.append(("background", location.name, style)) or SimpleNamespace(
            data=b"background", mime_type="image/png", provider="fake", model="fake-image",
        ), "background prompt",
    ))
    monkeypatch.setattr(tasks, "generate_prop_image", lambda item, *, style: (
        generated.append(("prop", item.name, style)) or SimpleNamespace(
            data=b"prop", mime_type="image/png", provider="fake", model="fake-image",
        ), "prop prompt",
    ))
    monkeypatch.setattr(tasks, "save_media_asset", lambda _bible, kind, _data, _mime, content: (
        saved.append((kind, content)) or {"asset_id": kind}
    ))
    monkeypatch.setattr(tasks, "record_generation", lambda *_args, **_kwargs: None)

    tasks._generate_background_and_props("bible")

    assert [item[0] for item in generated] == ["background", "prop"]
    assert all(item[2] == tasks.settings.visual_style for item in generated)
    assert [item[0] for item in saved] == ["background_image", "prop_reference_image"]


def test_shot_generation_receives_matching_background_and_prop_references(monkeypatch):
    background = {"asset_id": "bg-1", "content": {"location_name": "Old Pier", "mime_type": "image/png"}}
    prop = {"asset_id": "prop-1", "content": {"object_name": "Silver Key", "mime_type": "image/png"}}
    received = []
    monkeypatch.setattr(tasks, "_load_bible", lambda _bible_id: _source())
    monkeypatch.setattr(tasks, "_generate_background_and_props", lambda _bible_id: [])
    monkeypatch.setattr(tasks.memory_store, "get_story_bible", lambda _bible_id: {"project_id": "project-1"})
    monkeypatch.setattr(tasks.memory_store, "list_generated_assets", lambda *_args, **_kwargs: [])
    monkeypatch.setattr(tasks.memory_store, "get_generated_asset", lambda _asset_id: None)
    monkeypatch.setattr(tasks, "read_media_asset", lambda asset_id: (
        {}, b"background-bytes" if asset_id == "bg-1" else b"prop-bytes",
    ))
    monkeypatch.setattr(tasks, "_existing_media_assets", lambda _bible, kind: {
        "background_image": [background], "prop_reference_image": [prop],
    }.get(kind, []))
    monkeypatch.setattr(tasks, "generate_shot_image", lambda _shot, **kwargs: (
        received.extend(kwargs["references"]) or SimpleNamespace(
            data=b"frame", mime_type="image/png", provider="fake", model="fake-image",
        ), "prompt",
    ))
    monkeypatch.setattr(tasks, "critique_shot", lambda shot, *_args, **_kwargs: CriticScore(
        shot_id=shot.shot_id, passed=True, score=0.95, checks={"style": 0.95}, issues=[],
    ))
    monkeypatch.setattr(tasks, "save_media_asset", lambda *_args, **_kwargs: {"asset_id": "shot-image"})
    monkeypatch.setattr(tasks, "record_generation", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(tasks.memory_store, "save_generated_asset", lambda *_args: {"asset_id": "batch"})

    tasks._generate_images("bible", StoryboardPlan(story_title="Lantern Harbor", shots=[_shot()]))

    assert received == [(b"background-bytes", "image/png"), (b"prop-bytes", "image/png")]


def test_final_render_is_blocked_while_video_needs_review(monkeypatch):
    timeline = build_timeline(StoryboardPlan(story_title="Review gate", shots=[_shot()]))
    timeline_asset = {
        "asset_type": "timeline_manifest", "project_id": "project-1",
        "content": timeline.model_dump(),
    }
    video_asset = {
        "asset_type": "shot_video", "content": {"shot_id": _shot().shot_id, "needs_review": True},
    }
    monkeypatch.setattr(tasks.memory_store, "get_generated_asset", lambda _asset_id: timeline_asset)
    monkeypatch.setattr(tasks.memory_store, "list_generated_assets", lambda *_args, **_kwargs: [
        {"asset_id": "video-1", "asset_type": "shot_video"},
    ])
    monkeypatch.setattr(tasks.memory_store, "get_generated_asset", lambda asset_id: (
        timeline_asset if asset_id == "timeline-1" else video_asset
    ))
    renders = []
    monkeypatch.setattr(tasks, "render_timeline", lambda _timeline: renders.append(True))

    with pytest.raises(RuntimeError, match="Video shot .* needs review"):
        tasks._render_asset("bible", "timeline-1")
    assert renders == []


def test_failed_video_can_be_approved_through_media_api(monkeypatch):
    asset = {
        "asset_id": "video-1", "asset_type": "shot_video",
        "content": {"shot_id": _shot().shot_id, "needs_review": True},
    }
    updated = {}
    monkeypatch.setattr(media_api.settings, "auth_required", False)
    monkeypatch.setattr(media_api, "assert_asset_access", lambda *_args: asset)
    monkeypatch.setattr(media_api.store, "update_generated_asset_content", lambda asset_id, content: (
        updated.update(asset_id=asset_id, content=content) or {"asset_id": asset_id, "content": content}
    ), raising=False)

    response = TestClient(app).post("/api/v1/media/video-1/approve")

    assert response.status_code == 200
    assert response.json()["asset_type"] == "shot_video"
    assert updated["content"]["needs_review"] is False
    assert updated["content"]["review_status"] == "approved"

