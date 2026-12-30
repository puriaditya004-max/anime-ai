import json
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from anime_ai.ai.audio.planner import build_audio_plan
from anime_ai.ai.production.plans import AudioClip, EditTimeline, SubtitleCue, TimelineClip, build_timeline
from anime_ai.ai.storyboard.engine import StoryboardPlan, StoryboardShot
from anime_ai.core.config import settings
from anime_ai.rendering import ffmpeg
from anime_ai.workers import tasks


def _shot(shot_id="shot-1", duration=2.0, dialogue=None):
    return StoryboardShot(
        shot_id=shot_id, episode_number=1, scene_number=1,
        characters=["Mina"], location="Harbor", action="Mina watches the water.",
        emotion="quiet", duration_seconds=duration, dialogue=dialogue or [],
        dialogue_speakers=["Mina"] * len(dialogue or []), sound=["rain"],
    )


def test_long_measured_dialogue_extends_shot_and_following_scene_without_overlaps():
    first = _shot(duration=2.0, dialogue=["First line.", "Second line."])
    second = _shot("shot-2", duration=1.0)
    storyboard = StoryboardPlan(story_title="Timing", shots=[first, second])
    plan = build_audio_plan(
        storyboard, dialogue_durations={(first.shot_id, 0): 2.3, (first.shot_id, 1): 2.1},
    )
    timeline = build_timeline(storyboard, plan)

    assert timeline.video_clips[0].duration_seconds == pytest.approx(4.4)
    assert timeline.video_clips[1].start_seconds == pytest.approx(4.4)
    assert timeline.total_duration_seconds == pytest.approx(5.4)
    assert [cue.end_seconds for cue in timeline.subtitle_cues] == pytest.approx([2.3, 4.4])
    music = next(cue for cue in plan.cues if cue.category == "music")
    assert music.duration_seconds == pytest.approx(4.4)


def test_timeline_validation_rejects_dialogue_and_subtitle_drift_over_200ms():
    timeline = EditTimeline(
        story_title="Sync", total_duration_seconds=2.0,
        video_clips=[TimelineClip(shot_id="shot-1", start_seconds=0, duration_seconds=2)],
        audio_clips=[AudioClip(
            shot_id="shot-1", start_seconds=0.5, duration_seconds=0.8,
            media_path="voice.wav", category="voice", line_index=0,
        )],
    )
    timeline.subtitle_cues = [SubtitleCue(
        shot_id="shot-1", line_index=0, start_seconds=0, end_seconds=0.8, text="Hi",
    )]
    with pytest.raises(ffmpeg.RenderError, match="out of sync"):
        ffmpeg.validate_timeline_sync(timeline)


def test_srt_and_render_inputs_apply_opening_offset_transitions_and_color_grade(tmp_path, monkeypatch):
    (tmp_path / "assets").mkdir()
    for name in ("opening.png", "clip.mp4", "ending.mp4", "voice.wav"):
        (tmp_path / "assets" / name).write_bytes(b"media")
    timeline = EditTimeline(
        story_title="Intro and ending", total_duration_seconds=2.0,
        width=640, height=360,
        video_clips=[TimelineClip(
            shot_id="shot-1", start_seconds=0, duration_seconds=2,
            media_path="assets/clip.mp4", transition="fade",
        )],
        audio_clips=[AudioClip(
            shot_id="shot-1", start_seconds=0.2, duration_seconds=0.8,
            media_path="assets/voice.wav", category="voice", line_index=0,
        )],
        subtitle_cues=[SubtitleCue(
            shot_id="shot-1", line_index=0, start_seconds=0.2,
            end_seconds=1.0, text="Mina speaks.",
        )],
        opening_path="assets/opening.png", opening_duration_seconds=0.3,
        ending_path="assets/ending.mp4", ending_duration_seconds=0.4,
        color_grade="warm",
    )
    commands = []
    monkeypatch.setattr(settings, "storage_dir", str(tmp_path))
    monkeypatch.setattr(settings, "ffmpeg_path", "ffmpeg")
    monkeypatch.setattr(ffmpeg.shutil, "which", lambda binary: f"{binary}.exe")

    def fake_run(args, **_kwargs):
        commands.append(args)
        Path(args[-1]).write_bytes(b"rendered")
        return SimpleNamespace(returncode=0, stderr="", stdout="")

    monkeypatch.setattr(ffmpeg.subprocess, "run", fake_run)
    monkeypatch.setattr(ffmpeg, "probe_media", lambda _path: {
        "duration_seconds": 2.7, "width": 640, "height": 360,
        "video_duration_seconds": 2.7, "audio_duration_seconds": 2.7,
        "fps": 24.0, "has_audio": True,
    })

    result = ffmpeg.render_timeline(timeline)
    subtitle_path = tmp_path / "timed.srt"
    ffmpeg._write_srt(timeline, subtitle_path, offset_seconds=0.3)
    command = commands[0]
    graph = command[command.index("-filter_complex") + 1]

    assert result["expected_duration_seconds"] == pytest.approx(2.7)
    assert result["duration_delta_seconds"] == pytest.approx(0.0)
    assert result["av_sync_delta_seconds"] == pytest.approx(0.0)
    assert "-loop" in command and "-framerate" in command
    assert "adelay=500|500" in graph
    assert "colorbalance=rs=0.05" in graph
    assert graph.count("fade=") >= 3
    assert "apad=whole_dur=2.700" in graph
    assert "-t" in command and "2.700" in command
    assert "00:00:00,500 --> 00:00:01,300" in subtitle_path.read_text(encoding="utf-8")


def test_probe_media_parses_resolution_fps_duration_and_audio(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "ffprobe_path", "ffprobe")
    monkeypatch.setattr(ffmpeg.shutil, "which", lambda _binary: "ffprobe.exe")
    monkeypatch.setattr(ffmpeg.subprocess, "run", lambda *_args, **_kwargs: SimpleNamespace(
        returncode=0, stderr="", stdout=json.dumps({
            "format": {"duration": "12.5"},
            "streams": [
                {"codec_type": "video", "width": 1280, "height": 720, "r_frame_rate": "24/1", "duration": "12.4"},
                {"codec_type": "audio", "duration": "12.5"},
            ],
        }),
    ))

    assert ffmpeg.probe_media(tmp_path / "render.mp4") == {
        "duration_seconds": 12.5, "video_duration_seconds": 12.4,
        "audio_duration_seconds": 12.5, "width": 1280, "height": 720,
        "fps": 24.0, "has_audio": True,
    }


def test_renderer_rejects_audio_video_duration_mismatch_above_200ms(tmp_path, monkeypatch):
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "clip.mp4").write_bytes(b"video")
    (tmp_path / "assets" / "voice.wav").write_bytes(b"audio")
    monkeypatch.setattr(settings, "storage_dir", str(tmp_path))
    monkeypatch.setattr(settings, "ffmpeg_path", "ffmpeg")
    monkeypatch.setattr(ffmpeg.shutil, "which", lambda _binary: "ffmpeg.exe")
    monkeypatch.setattr(ffmpeg.subprocess, "run", lambda args, **_kwargs: (
        Path(args[-1]).write_bytes(b"rendered"),
        SimpleNamespace(returncode=0, stderr="", stdout=""),
    )[1])
    monkeypatch.setattr(ffmpeg, "probe_media", lambda _path: {
        "duration_seconds": 2.0, "video_duration_seconds": 2.0,
        "audio_duration_seconds": 2.25, "width": 1280, "height": 720,
        "fps": 24.0, "has_audio": True,
    })
    timeline = EditTimeline(
        story_title="A/V drift", total_duration_seconds=2,
        video_clips=[TimelineClip(
            shot_id="shot-1", start_seconds=0, duration_seconds=2, media_path="assets/clip.mp4",
        )],
        audio_clips=[AudioClip(
            shot_id="shot-1", start_seconds=0, duration_seconds=2,
            media_path="assets/voice.wav", category="voice",
        )],
    )

    with pytest.raises(ffmpeg.RenderError, match="audio and video streams differ"):
        ffmpeg.render_timeline(timeline)


def test_render_worker_binds_each_audio_timeline_cue_to_its_matching_asset(tmp_path, monkeypatch):
    shot = _shot(dialogue=["First line.", "Second line."])
    storyboard = StoryboardPlan(story_title="Asset mapping", shots=[shot])
    plan = build_audio_plan(
        storyboard, dialogue_durations={(shot.shot_id, 0): 0.7, (shot.shot_id, 1): 0.8},
    )
    timeline = build_timeline(storyboard, plan)
    timeline_asset = {
        "asset_type": "timeline_manifest", "project_id": "project-1",
        "content": timeline.model_dump(),
    }
    assets = {
        "video": {"asset_id": "video", "asset_type": "shot_video", "content": {
            "shot_id": shot.shot_id, "file_path": "assets/clip.mp4",
        }},
        "voice-0": {"asset_id": "voice-0", "asset_type": "dialogue_audio", "content": {
            "shot_id": shot.shot_id, "line_index": 0, "dialogue": "First line.", "file_path": "assets/voice-0.wav",
        }},
        "voice-1": {"asset_id": "voice-1", "asset_type": "dialogue_audio", "content": {
            "shot_id": shot.shot_id, "line_index": 1, "dialogue": "Second line.", "file_path": "assets/voice-1.wav",
        }},
        "music": {"asset_id": "music", "asset_type": "music_audio", "content": {
            "shot_id": shot.shot_id, "file_path": "assets/music.wav",
        }},
        "sfx": {"asset_id": "sfx", "asset_type": "sfx_audio", "content": {
            "shot_id": shot.shot_id, "prompt": "rain", "file_path": "assets/rain.wav",
        }},
    }
    rows = [{"asset_id": key, "asset_type": item["asset_type"]} for key, item in assets.items()]
    for name in ("clip.mp4", "voice-0.wav", "voice-1.wav", "music.wav", "rain.wav"):
        target = tmp_path / "assets" / name
        target.parent.mkdir(exist_ok=True)
        target.write_bytes(b"source")
    (tmp_path / "renders").mkdir()
    (tmp_path / "renders" / "final.mp4").write_bytes(b"rendered")
    monkeypatch.setattr(settings, "storage_dir", str(tmp_path))
    monkeypatch.setattr(tasks.memory_store, "get_generated_asset", lambda key: (
        timeline_asset if key == "timeline-id" else assets.get(key)
    ))
    monkeypatch.setattr(tasks.memory_store, "list_generated_assets", lambda *_args, **_kwargs: rows)
    monkeypatch.setattr(tasks, "_latest_generated_asset", lambda *_args, **_kwargs: None)
    captured = []
    monkeypatch.setattr(tasks, "render_timeline", lambda value: (
        captured.append(value) or {"file_path": "renders/final.mp4", "mime_type": "video/mp4"}
    ))
    monkeypatch.setattr(tasks, "save_media_asset", lambda *args, **_kwargs: {
        "asset_id": "final", "content": args[-1],
    })

    tasks._render_asset("bible-1", "timeline-id")

    assert [(clip.category, clip.line_index, clip.media_path) for clip in captured[0].audio_clips] == [
        ("music", None, "assets/music.wav"),
        ("voice", 0, "assets/voice-0.wav"),
        ("voice", 1, "assets/voice-1.wav"),
        ("sfx", None, "assets/rain.wav"),
    ]


@pytest.mark.skipif(
    not shutil.which(settings.ffmpeg_path) or not shutil.which(settings.ffprobe_path),
    reason="FFmpeg and FFprobe must be installed for the real MP4 integration test.",
)
def test_real_ffmpeg_render_is_probed_for_mp4_streams(tmp_path):
    source = tmp_path / "assets" / "source.mp4"
    source.parent.mkdir()
    audio = tmp_path / "assets" / "voice.wav"
    generated_video = subprocess.run(
        [shutil.which(settings.ffmpeg_path), "-y", "-hide_banner", "-loglevel", "error",
         "-f", "lavfi", "-i", "color=c=navy:s=320x240:r=24:d=1.2", "-an",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", str(source)],
        capture_output=True, text=True, timeout=60,
    )
    generated_audio = subprocess.run(
        [shutil.which(settings.ffmpeg_path), "-y", "-hide_banner", "-loglevel", "error",
         "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=0.7",
         "-c:a", "pcm_s16le", str(audio)],
        capture_output=True, text=True, timeout=60,
    )
    assert generated_video.returncode == 0, generated_video.stderr
    assert generated_audio.returncode == 0, generated_audio.stderr
    timeline = EditTimeline(
        story_title="Real renderer proof", total_duration_seconds=1.2,
        width=640, height=360,
        video_clips=[TimelineClip(
            shot_id="shot-1", start_seconds=0, duration_seconds=1.2,
            media_path="assets/source.mp4", transition="fade",
        )],
        audio_clips=[AudioClip(
            shot_id="shot-1", start_seconds=0.1, duration_seconds=0.7,
            media_path="assets/voice.wav", category="voice",
        )],
    )

    old_storage = settings.storage_dir
    settings.storage_dir = str(tmp_path)
    try:
        result = ffmpeg.render_timeline(timeline)
    finally:
        settings.storage_dir = old_storage

    assert (result["width"], result["height"], result["fps"]) == (640, 360, 24)
    assert result["av_sync_delta_seconds"] <= 0.2
    assert ffmpeg.probe_media(tmp_path / result["file_path"])["has_audio"] is True
