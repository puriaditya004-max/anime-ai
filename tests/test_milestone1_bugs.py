from io import BytesIO
from types import SimpleNamespace
import wave

import pytest
from fastapi.testclient import TestClient

from anime_ai.ai.audio.planner import build_audio_plan
from anime_ai.ai.critic.media import CriticScore, critique_shot
from anime_ai.ai.episode.planner import EpisodePlan, PlannedEpisode, PlannedScene
from anime_ai.ai.lipsync.engine import build_lip_sync_plan
from anime_ai.ai.memory import store as memory_store
from anime_ai.ai.motion.engine import motion_prompt
from anime_ai.ai.production.plans import build_timeline
from anime_ai.ai.storyboard.engine import StoryboardPlan, StoryboardShot, build_storyboard, build_storyboard_with_ai
from anime_ai.api.v1 import media as media_api
from anime_ai.main import app
from anime_ai.workers import tasks


def _wav_bytes(duration=0.75, rate=24000):
    output = BytesIO()
    with wave.open(output, "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(rate)
        audio.writeframes(b"\x00\x00" * int(duration * rate))
    return output.getvalue()


def shot(**overrides):
    values = {
        "shot_id": "E01-S01-SH01",
        "episode_number": 1,
        "scene_number": 1,
        "characters": ["Ayan"],
        "location": "Ashiro",
        "action": "Ayan waits beside the gate",
        "emotion": "tense",
        "duration_seconds": 5.0,
    }
    values.update(overrides)
    return StoryboardShot(**values)


def test_motion_prompt_accepts_multiple_sound_cues():
    result = motion_prompt(shot(sound=["rain", "wind"]))
    assert "rain moves naturally" in result
    assert "respond to the wind" in result


def test_45_second_scene_is_split_to_supported_video_durations():
    plan = EpisodePlan(
        story_title="The Blade of Kage",
        episodes=[PlannedEpisode(
            episode_number=1,
            title="Episode 1",
            scenes=[PlannedScene(
                scene_number=1, event_order=1, summary="Ayan crosses the valley",
                characters=["Ayan"], location="Ashiro", duration_seconds=45.0,
            )],
        )],
    )
    storyboard = build_storyboard(plan)
    assert len(storyboard.shots) == 5
    assert all(3 <= item.duration_seconds <= 10 for item in storyboard.shots)
    timeline = build_timeline(storyboard)
    assert sum(item.duration_seconds for item in timeline.video_clips) == pytest.approx(45)
    assert timeline.total_duration_seconds == pytest.approx(45)

    class StaticStoryboardLLM:
        def generate_structured(self, _prompt, _schema, *, system=None, temperature=0.2):
            return StoryboardPlan(story_title=plan.story_title, shots=[StoryboardShot(
                shot_id="ai-shot", episode_number=1, scene_number=1, action="Ayan crosses the valley",
                duration_seconds=45.0,
            )])

    ai_storyboard = build_storyboard_with_ai(plan, llm=StaticStoryboardLLM())
    assert len(ai_storyboard.shots) == 5
    assert sum(item.duration_seconds for item in ai_storyboard.shots) == pytest.approx(45)

def test_dialogue_speakers_are_used_by_subtitles_audio_plan_lipsync_and_voice(monkeypatch):
    dialogue_shot = shot(
        emotion="",
        characters=["Ayan", "Ryu"],
        dialogue=["I found it.", "Keep it safe."],
        dialogue_speakers=["Ryu", "Ayan"],
    )
    storyboard = StoryboardPlan(story_title="The Blade of Kage", shots=[dialogue_shot])

    timeline = build_timeline(storyboard)
    assert [cue.speaker for cue in timeline.subtitle_cues] == ["Ryu", "Ayan"]
    audio = build_audio_plan(storyboard, voices={"Ryu": "voice-ryu", "Ayan": "voice-ayan"})
    assert [cue.character for cue in audio.cues if cue.category == "voice"] == ["Ryu", "Ayan"]
    assert [cue.voice for cue in audio.cues if cue.category == "voice"] == ["voice-ryu", "voice-ayan"]
    lip_sync = build_lip_sync_plan(storyboard.story_title, storyboard.shots)
    assert [(track.character, track.dialogue) for track in lip_sync.tracks] == [
        ("Ryu", "I found it."), ("Ayan", "Keep it safe.")
    ]

    voices = []
    metadata = []
    batches = []
    bible = SimpleNamespace(characters=[
        SimpleNamespace(name="Ayan", voice_profile="voice-ayan"),
        SimpleNamespace(name="Ryu", voice_profile="voice-ryu"),
    ])
    monkeypatch.setattr(tasks, "_load_bible", lambda _bible_id: bible)
    monkeypatch.setattr(tasks, "synthesize_dialogue", lambda _shot, voice: (
        voices.append(voice) or SimpleNamespace(
            data=_wav_bytes(), mime_type="audio/wav", provider="fake", model="fake-model"
        ), "fake prompt"
    ))
    monkeypatch.setattr(tasks, "save_media_asset", lambda _bible, _kind, _data, _mime, info: (
        metadata.append(info) or {"asset_id": f"audio-{len(metadata)}"}
    ))
    monkeypatch.setattr(tasks, "record_generation", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(tasks.memory_store, "save_generated_asset", lambda _bible, _kind, content: (
        batches.append(content) or {"asset_id": "batch"}
    ))
    tasks._generate_audio("bible", storyboard)
    assert voices == ["voice-ryu", "voice-ayan"]
    assert [item["character"] for item in metadata] == ["Ryu", "Ayan"]
    assert [item["duration_seconds"] for item in metadata] == [0.75, 0.75]
    assert [item["line_index"] for item in metadata] == [0, 1]
    assert [item["duration_seconds"] for item in batches[0]["dialogue_durations"]] == [0.75, 0.75]


def test_critic_allows_scenery_without_character_or_location():
    scenery = shot(characters=[], location="", action="Clouds drift above the quiet valley")
    report = critique_shot(scenery)
    assert report.passed is True
    assert not any("character_reference" in issue or "location" in issue for issue in report.issues)


def test_three_failed_image_reviews_mark_asset_for_review(monkeypatch):
    storyboard_shot = shot()
    storyboard = StoryboardPlan(story_title="The Blade of Kage", shots=[storyboard_shot])
    bible = SimpleNamespace(characters=[], locations=[], objects=[])
    calls = []
    saved = []
    monkeypatch.setattr(tasks, "_load_bible", lambda _bible_id: bible)
    monkeypatch.setattr(tasks.memory_store, "get_story_bible", lambda _bible_id: {"project_id": "p"})
    monkeypatch.setattr(tasks.memory_store, "list_generated_assets", lambda *_args, **_kwargs: [])
    monkeypatch.setattr(tasks, "generate_shot_image", lambda *_args, **_kwargs: (
        calls.append(True) or SimpleNamespace(
            data=b"fake-image", mime_type="image/png", provider="fake", model="fake-model"
        ), "fake prompt"
    ))
    monkeypatch.setattr(tasks, "critique_shot", lambda current, *_args, **_kwargs: CriticScore(
        shot_id=current.shot_id, passed=False, score=0.2,
        checks={"background": 0.2}, issues=["background mismatch"],
    ))
    monkeypatch.setattr(tasks, "save_media_asset", lambda _bible, kind, _data, _mime, info: (
        saved.append((kind, info)) or {"asset_id": "image-1"}
    ))
    monkeypatch.setattr(tasks, "record_generation", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(tasks.memory_store, "save_generated_asset", lambda *_args, **_kwargs: {"asset_id": "batch"})

    tasks._generate_images("bible", storyboard)
    assert len(calls) == 3
    kind, content = saved[0]
    assert kind == "shot_image"
    assert content["needs_review"] is True
    assert content["review_status"] == "needs_review"


def test_render_is_blocked_while_latest_shot_image_needs_review(monkeypatch):
    storyboard = StoryboardPlan(story_title="The Blade of Kage", shots=[shot()])
    timeline = build_timeline(storyboard)
    timeline_asset = {
        "asset_type": "timeline_manifest", "project_id": "p", "content": timeline.model_dump()
    }
    image_asset = {
        "asset_type": "shot_image", "content": {"shot_id": "E01-S01-SH01", "needs_review": True}
    }
    monkeypatch.setattr(tasks.memory_store, "get_generated_asset", lambda asset_id: (
        timeline_asset if asset_id == "timeline" else image_asset
    ))
    monkeypatch.setattr(tasks.memory_store, "list_generated_assets", lambda *_args, **_kwargs: [
        {"asset_id": "image", "asset_type": "shot_image"}
    ])
    render_calls = []
    monkeypatch.setattr(tasks, "render_timeline", lambda _timeline: render_calls.append(True))

    with pytest.raises(RuntimeError, match="needs review"):
        tasks._render_asset("bible", "timeline")
    assert render_calls == []


def test_reviewed_image_can_be_approved_through_media_api(monkeypatch):
    asset = {
        "asset_id": "image-1", "asset_type": "shot_image",
        "content": {"shot_id": "E01-S01-SH01", "needs_review": True},
    }
    saved = {}
    monkeypatch.setattr(media_api.settings, "auth_required", False)
    monkeypatch.setattr(media_api, "assert_asset_access", lambda _asset_id, _user_id: asset)
    monkeypatch.setattr(media_api.store, "update_generated_asset_content", lambda asset_id, content: (
        saved.update(asset_id=asset_id, content=content) or {"asset_id": asset_id, "content": content}
    ), raising=False)

    response = TestClient(app).post("/api/v1/media/image-1/approve")
    assert response.status_code == 200
    assert saved["content"]["needs_review"] is False
    assert saved["content"]["review_status"] == "approved"
def test_asset_review_status_update_persists_in_memory_store(tmp_path, monkeypatch):
    monkeypatch.setattr(memory_store.settings, "storage_dir", str(tmp_path))
    project = memory_store.create_project("M1 test")
    bible = memory_store.save_story_bible({"title": "M1 test"}, project_id=project["project_id"])
    asset = memory_store.save_generated_asset(bible["bible_id"], "shot_image", {
        "shot_id": "E01-S01-SH01", "needs_review": True, "review_status": "needs_review",
    })

    updated = memory_store.update_generated_asset_content(asset["asset_id"], {
        "shot_id": "E01-S01-SH01", "needs_review": False, "review_status": "approved",
    })

    assert updated["content"]["needs_review"] is False
    assert updated["content"]["review_status"] == "approved"
