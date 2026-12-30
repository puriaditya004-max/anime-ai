from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
import wave

import pytest

from anime_ai.ai.audio.engine import (
    GeneratedMedia, _sfx_wave, generate_scene_music, measure_audio_duration,
)
from anime_ai.ai.audio.planner import build_audio_plan
from anime_ai.ai.lipsync.engine import build_lip_sync_plan
from anime_ai.ai.production.plans import EditTimeline, TimelineClip, AudioClip, build_timeline
from anime_ai.ai.storyboard.engine import StoryboardPlan, StoryboardShot
from anime_ai.core.config import settings
from anime_ai.rendering import ffmpeg
from anime_ai.workers import tasks


def _wav(duration: float, rate: int = 24000) -> bytes:
    buffer = BytesIO()
    with wave.open(buffer, "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(rate)
        audio.writeframes(b"\x00\x00" * round(duration * rate))
    return buffer.getvalue()


def _dialogue_shot():
    return StoryboardShot(
        shot_id="E01-S01-SH01", episode_number=1, scene_number=1,
        characters=["Ayan", "Ryu"], location="Ashiro", action="They exchange a warning.",
        emotion="tense", duration_seconds=5,
        dialogue=["Stay back.", "I understand."], dialogue_speakers=["Ryu", "Ayan"],
        sound=["rain"],
    )


def test_wav_duration_is_measured_from_real_frames():
    assert measure_audio_duration(_wav(1.375), "audio/wav") == pytest.approx(1.375)


def test_invalid_wav_does_not_get_a_guessed_duration():
    with pytest.raises(ValueError, match="invalid WAV"):
        measure_audio_duration(b"not a wav", "audio/wav")


def test_resumed_dialogue_asset_gets_measured_timing_metadata(monkeypatch):
    asset = {"asset_id": "voice-1", "content": {
        "file_path": "assets/generated/voice.wav", "mime_type": "audio/wav",
    }}
    updates = []
    monkeypatch.setattr(tasks, "read_media_asset", lambda _asset_id: (asset, _wav(2.25)))
    monkeypatch.setattr(tasks.memory_store, "update_generated_asset_content", lambda asset_id, content: (
        updates.append((asset_id, dict(content))) or {"asset_id": asset_id, "content": content}
    ))

    duration = tasks._audio_duration_for_asset(asset)

    assert duration == pytest.approx(2.25)
    assert updates[0][0] == "voice-1"
    assert updates[0][1]["timing_source"] == "measured_audio"


def test_audio_and_subtitle_timing_uses_measured_dialogue_and_fixed_character_voices():
    shot = _dialogue_shot()
    storyboard = StoryboardPlan(story_title="Audio timing", shots=[shot])
    durations = {(shot.shot_id, 0): 1.25, (shot.shot_id, 1): 2.1}
    plan = build_audio_plan(
        storyboard, dialogue_durations=durations,
        voices={"Ryu": "Puck", "Ayan": "Kore"},
    )
    voices = [cue for cue in plan.cues if cue.category == "voice"]
    timeline = build_timeline(storyboard, plan)

    assert [(cue.character, cue.voice) for cue in voices] == [("Ryu", "Puck"), ("Ayan", "Kore")]
    assert [(cue.start_seconds, cue.duration_seconds) for cue in voices] == [(0.0, 1.25), (1.25, 2.1)]
    assert [(cue.start_seconds, cue.end_seconds) for cue in timeline.subtitle_cues] == [
        (0.0, 1.25), (1.25, 3.35),
    ]
    assert {cue.category: cue.gain for cue in timeline.audio_clips} == {
        "music": 0.22, "voice": 1.0, "sfx": 0.7,
    }


def test_lip_sync_track_and_visemes_use_measured_duration_and_line_start():
    shot = _dialogue_shot()
    following = shot.model_copy(update={"shot_id": "E01-S01-SH02", "dialogue": ["Next."], "dialogue_speakers": ["Ayan"]})
    plan = build_lip_sync_plan(
        "Audio timing", [shot, following],
        audio_durations={(shot.shot_id, 0): 1.25, (shot.shot_id, 1): 2.1, (following.shot_id, 0): 0.8},
    )

    first, second, third = plan.tracks
    assert first.duration_source == "measured_audio"
    assert first.start_seconds == 0
    assert first.end_seconds == pytest.approx(1.25)
    assert second.start_seconds == pytest.approx(1.25)
    assert second.end_seconds == pytest.approx(3.35)
    assert third.start_seconds == pytest.approx(5.0)
    assert sum(cue.end_seconds - cue.start_seconds for cue in first.cues) == pytest.approx(1.25)


def test_procedural_effect_library_returns_real_wav_and_rejects_unknown_cues():
    rain = _sfx_wave("rain", 0.8)
    wind = _sfx_wave("wind", 0.8)
    assert rain.startswith(b"RIFF") and wind.startswith(b"RIFF")
    assert rain != wind
    assert measure_audio_duration(rain, "audio/wav") == pytest.approx(0.8, abs=0.001)
    with pytest.raises(ValueError, match="No original SFX recipe"):
        _sfx_wave("an unfamiliar cue")


def test_scene_music_prompt_uses_scene_emotion_location_and_atmosphere(monkeypatch):
    prompts = []

    class Provider:
        def generate_music(self, prompt, duration_seconds):
            prompts.append((prompt, duration_seconds))
            return GeneratedMedia(b"music", "audio/wav", "fake", "fake-music")

    monkeypatch.setattr("anime_ai.ai.audio.engine.get_media_provider", lambda: Provider())
    media, prompt = generate_scene_music(_dialogue_shot())
    assert media.provider == "fake"
    assert "tense" in prompt and "Ashiro" in prompt and "rain" in prompt
    assert prompts[0][1] == 5


def test_ffmpeg_applies_music_ducking_and_category_gain(tmp_path, monkeypatch):
    media_dir = tmp_path / "assets"
    media_dir.mkdir()
    for filename in ("clip.mp4", "voice.wav", "music.wav", "rain.wav"):
        (media_dir / filename).write_bytes(b"fake media")
    timeline = EditTimeline(
        story_title="Mix test", total_duration_seconds=5,
        video_clips=[TimelineClip(shot_id="shot-1", start_seconds=0, duration_seconds=5, media_path="assets/clip.mp4")],
        audio_clips=[
            AudioClip(shot_id="shot-1", start_seconds=0.1, duration_seconds=1.25, media_path="assets/voice.wav", category="dialogue", gain=1.0),
            AudioClip(shot_id="shot-1", start_seconds=0, duration_seconds=5, media_path="assets/music.wav", category="music", gain=0.22),
            AudioClip(shot_id="shot-1", start_seconds=0, duration_seconds=1.5, media_path="assets/rain.wav", category="sfx", gain=0.7),
        ],
    )
    commands = []
    monkeypatch.setattr(settings, "storage_dir", str(tmp_path))
    monkeypatch.setattr(settings, "ffmpeg_path", "ffmpeg")
    monkeypatch.setattr(ffmpeg.shutil, "which", lambda _binary: "ffmpeg.exe")

    def fake_run(args, **_kwargs):
        commands.append(args)
        Path(args[-1]).write_bytes(b"rendered")
        return SimpleNamespace(returncode=0, stderr="")

    monkeypatch.setattr(ffmpeg.subprocess, "run", fake_run)
    monkeypatch.setattr(ffmpeg, "probe_media", lambda _path: {
        "duration_seconds": 5.0, "video_duration_seconds": 5.0,
        "audio_duration_seconds": 5.0, "width": 1280, "height": 720,
        "fps": 24.0, "has_audio": True,
    })
    result = ffmpeg.render_timeline(timeline)
    filter_graph = commands[0][commands[0].index("-filter_complex") + 1]

    assert result["audio_clips"] == 3
    assert "sidechaincompress" in filter_graph
    assert "volume=0.2200" in filter_graph
    assert "volume=0.7000" in filter_graph
    assert "[voiceout]" in filter_graph

