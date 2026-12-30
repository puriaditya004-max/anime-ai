from __future__ import annotations

import json
import math
import shutil
import subprocess
import tempfile
from pathlib import Path
from uuid import uuid4

from anime_ai.ai.production.plans import EditTimeline
from anime_ai.core.config import settings


class RenderError(RuntimeError):
    pass


def _within_storage(path: str) -> Path:
    root = Path(settings.storage_dir).resolve()
    candidate = (root / path).resolve()
    if root not in candidate.parents:
        raise RenderError("Timeline media path escapes the configured storage directory.")
    if not candidate.is_file():
        raise RenderError(f"Timeline media file is missing: {path}")
    return candidate


def _srt_time(seconds: float) -> str:
    value = max(0, round(seconds * 1000))
    hours, value = divmod(value, 3_600_000)
    minutes, value = divmod(value, 60_000)
    secs, millis = divmod(value, 1000)
    return f"{hours:02}:{minutes:02}:{secs:02},{millis:03}"


def _write_srt(timeline: EditTimeline, path: Path, offset_seconds: float = 0.0) -> None:
    rows = []
    for index, cue in enumerate(getattr(timeline, "subtitle_cues", []), 1):
        rows.extend([
            str(index),
            f"{_srt_time(cue.start_seconds + offset_seconds)} --> {_srt_time(cue.end_seconds + offset_seconds)}",
            cue.text.replace("\n", " ").strip(),
            "",
        ])
    path.write_text("\n".join(rows), encoding="utf-8")


def validate_timeline_sync(timeline: EditTimeline, tolerance_seconds: float = 0.2) -> None:
    if not math.isfinite(tolerance_seconds) or tolerance_seconds < 0:
        raise RenderError("Timeline sync tolerance must be finite and non-negative.")
    cursor = 0.0
    for clip in timeline.video_clips:
        duration = float(clip.duration_seconds)
        start = float(clip.start_seconds)
        if not math.isfinite(duration) or duration <= 0 or not math.isfinite(start):
            raise RenderError("Video clip start and duration must be finite; duration must be positive.")
        if abs(start - cursor) > tolerance_seconds:
            raise RenderError("Video clips must be contiguous on the timeline within 0.2 seconds.")
        cursor = start + duration
    if abs(float(timeline.total_duration_seconds) - cursor) > tolerance_seconds:
        raise RenderError("Timeline duration does not match the combined video clip duration.")

    for cue in timeline.subtitle_cues:
        if (
            not math.isfinite(float(cue.start_seconds))
            or not math.isfinite(float(cue.end_seconds))
            or cue.start_seconds < 0
            or cue.end_seconds <= cue.start_seconds
            or cue.end_seconds > cursor + tolerance_seconds
        ):
            raise RenderError("Subtitle cue is outside the video timeline.")
        if cue.shot_id and cue.line_index is not None:
            voice = next((clip for clip in timeline.audio_clips if (
                clip.shot_id == cue.shot_id and clip.line_index == cue.line_index
                and clip.category.casefold() in {"voice", "dialogue"}
            )), None)
            if voice and (
                abs(voice.start_seconds - cue.start_seconds) > tolerance_seconds
                or abs((voice.start_seconds + voice.duration_seconds) - cue.end_seconds) > tolerance_seconds
            ):
                raise RenderError("Dialogue audio and its subtitle are out of sync by more than 0.2 seconds.")
    for clip in timeline.audio_clips:
        if (
            not math.isfinite(float(clip.start_seconds))
            or not math.isfinite(float(clip.duration_seconds))
            or clip.start_seconds < 0
            or clip.duration_seconds <= 0
            or clip.start_seconds + clip.duration_seconds > cursor + tolerance_seconds
        ):
            raise RenderError("Audio clip is outside the video timeline.")


def probe_media(path: Path) -> dict:
    binary = shutil.which(settings.ffprobe_path)
    if not binary:
        raise RenderError(
            f"FFprobe was not found at '{settings.ffprobe_path}'. Install FFmpeg or set FFPROBE_PATH."
        )
    result = subprocess.run(
        [binary, "-v", "error", "-show_entries",
         "format=duration:stream=codec_type,width,height,r_frame_rate,duration", "-of", "json", str(path)],
        capture_output=True, text=True, timeout=60, check=False,
    )
    if result.returncode:
        raise RenderError((result.stderr or "FFprobe could not inspect the rendered MP4.")[-2000:])
    try:
        data = json.loads(result.stdout)
        streams = data["streams"]
        video = next(stream for stream in streams if stream.get("codec_type") == "video")
        duration = float(data["format"]["duration"])
        video_duration = float(video.get("duration") or duration)
        numerator, denominator = video["r_frame_rate"].split("/", 1)
        fps = float(numerator) / float(denominator)
        audio_stream = next((stream for stream in streams if stream.get("codec_type") == "audio"), None)
        audio_duration = float(audio_stream.get("duration") or duration) if audio_stream else None
    except (KeyError, StopIteration, TypeError, ValueError, ZeroDivisionError) as exc:
        raise RenderError("FFprobe returned incomplete or invalid MP4 stream metadata.") from exc
    durations = [duration, video_duration, fps] + ([audio_duration] if audio_duration is not None else [])
    if any(not math.isfinite(value) or value <= 0 for value in durations):
        raise RenderError("FFprobe returned a non-positive MP4 duration or frame rate.")
    return {
        "duration_seconds": duration,
        "video_duration_seconds": video_duration,
        "audio_duration_seconds": audio_duration,
        "width": int(video.get("width", 0)),
        "height": int(video.get("height", 0)),
        "fps": fps,
        "has_audio": any(stream.get("codec_type") == "audio" for stream in streams),
    }


def render_timeline(timeline: EditTimeline, output_path: str | None = None) -> dict:
    binary = shutil.which(settings.ffmpeg_path)
    if not binary:
        raise RenderError(
            f"FFmpeg was not found at '{settings.ffmpeg_path}'. Install FFmpeg or set FFMPEG_PATH."
        )
    clips = [clip for clip in timeline.video_clips if clip.media_path]
    if len(clips) != len(timeline.video_clips):
        raise RenderError("Every timeline shot needs a generated video asset before rendering.")
    if not clips:
        raise RenderError("Timeline has no generated video clips to render.")
    validate_timeline_sync(timeline)
    if timeline.width <= 0 or timeline.height <= 0 or timeline.fps <= 0:
        raise RenderError("Render width, height, and fps must be positive.")
    videos = []
    durations = []
    transitions = []
    if timeline.opening_path:
        duration = float(timeline.opening_duration_seconds)
        if not math.isfinite(duration) or duration <= 0:
            raise RenderError("Opening duration must be positive and finite.")
        videos.append(_within_storage(timeline.opening_path))
        durations.append(duration)
        transitions.append(("fade", min(0.3, duration / 2), 0.0))
    for clip in clips:
        videos.append(_within_storage(clip.media_path))
        durations.append(float(clip.duration_seconds))
        transitions.append((clip.transition, clip.fade_in_seconds, clip.fade_out_seconds))
    if timeline.ending_path:
        duration = float(timeline.ending_duration_seconds)
        if not math.isfinite(duration) or duration <= 0:
            raise RenderError("Ending duration must be positive and finite.")
        videos.append(_within_storage(timeline.ending_path))
        durations.append(duration)
        transitions.append(("fade", 0.0, min(0.3, duration / 2)))
    audio_clips = [clip for clip in getattr(timeline, "audio_clips", []) if clip.media_path]
    audios = [_within_storage(clip.media_path) for clip in audio_clips]
    opening_offset = float(timeline.opening_duration_seconds) if timeline.opening_path else 0.0
    output_duration = sum(durations)
    root = Path(settings.storage_dir).resolve()
    render_dir = root / "renders"
    render_dir.mkdir(parents=True, exist_ok=True)
    destination = Path(output_path).resolve() if output_path else render_dir / f"{uuid4().hex}.mp4"
    if root not in destination.parents:
        raise RenderError("Render output must stay inside configured storage.")
    destination.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="anime-render-") as temporary:
        srt_path = Path(temporary) / "subtitles.srt"
        _write_srt(timeline, srt_path, offset_seconds=opening_offset)
        args = [binary, "-y", "-hide_banner", "-loglevel", "error"]
        image_suffixes = {".bmp", ".jpeg", ".jpg", ".png", ".tif", ".tiff", ".webp"}
        for path, duration in zip(videos, durations):
            if path.suffix.casefold() in image_suffixes:
                args.extend(["-loop", "1", "-framerate", str(max(1, timeline.fps)), "-t", f"{duration:.3f}"])
            args.extend(["-i", str(path)])
        for path in audios:
            args.extend(["-i", str(path)])
        has_subtitles = bool(getattr(timeline, "subtitle_cues", []))
        filters = []
        for index, duration in enumerate(durations):
            transition, requested_fade_in, requested_fade_out = transitions[index]
            duration = max(0.1, duration)
            if any(not math.isfinite(float(value)) or float(value) < 0 for value in (requested_fade_in, requested_fade_out)):
                raise RenderError("Fade durations must be finite and non-negative.")
            fade_in = min(float(requested_fade_in), duration / 2)
            fade_out = min(float(requested_fade_out), duration / 2)
            video_filter = (
                f"[{index}:v]setpts=PTS-STARTPTS,tpad=stop_mode=clone:stop_duration={duration:.3f},"
                f"trim=duration={duration:.3f},setpts=PTS-STARTPTS,"
                f"fps={max(1, int(timeline.fps))},scale={timeline.width}:{timeline.height}:force_original_aspect_ratio=decrease,"
                f"pad={timeline.width}:{timeline.height}:(ow-iw)/2:(oh-ih)/2,setsar=1,format=yuv420p"
            )
            if transition == "fade" and not fade_in:
                fade_in = min(0.35, duration / 2)
            if transition == "fade" and not fade_out:
                fade_out = min(0.35, duration / 2)
            if transition not in {"cut", "fade"}:
                raise RenderError(f"Unsupported transition: {transition}")
            grade = {"warm": "colorbalance=rs=0.05:gs=0.01:bs=-0.04", "cool": "colorbalance=rs=-0.04:gs=0.00:bs=0.05", "cinematic": "eq=contrast=1.08:saturation=1.12"}.get(timeline.color_grade.casefold())
            if grade:
                video_filter += f",{grade}"
            if fade_in:
                video_filter += f",fade=t=in:st=0:d={fade_in:.3f}"
            if fade_out:
                video_filter += f",fade=t=out:st={max(0, duration-fade_out):.3f}:d={fade_out:.3f}"
            filters.append(video_filter + f"[v{index}]")
        video_labels = "".join(f"[v{index}]" for index in range(len(videos)))
        filters.append(f"{video_labels}concat=n={len(videos)}:v=1:a=0[vout]")

        audio_groups = {"voice": [], "music": [], "sfx": []}
        for offset, clip in enumerate(audio_clips):
            input_index = len(videos) + offset
            delay = max(0, round((float(clip.start_seconds) + opening_offset) * 1000))
            gain = float(getattr(clip, "gain", 1.0))
            if not math.isfinite(gain) or gain < 0:
                raise RenderError("Audio clip gain must be a finite non-negative value.")
            label = f"a{offset}"
            filters.append(
                f"[{input_index}:a]atrim=duration={max(0.1, float(clip.duration_seconds)):.3f},"
                f"asetpts=PTS-STARTPTS,volume={gain:.4f},adelay={delay}|{delay}[{label}]"
            )
            category = clip.category.casefold()
            group = "voice" if category in {"voice", "dialogue"} else category
            audio_groups[group if group in audio_groups else "sfx"].append(label)

        def mix_group(labels: list[str], name: str) -> str | None:
            if not labels:
                return None
            if len(labels) == 1:
                return labels[0]
            output = f"{name}bus"
            filters.append(
                "".join(f"[{label}]" for label in labels)
                + f"amix=inputs={len(labels)}:duration=longest:normalize=0[{output}]"
            )
            return output

        voice_bus = mix_group(audio_groups["voice"], "voice")
        music_bus = mix_group(audio_groups["music"], "music")
        sfx_bus = mix_group(audio_groups["sfx"], "sfx")
        final_labels = []
        if voice_bus and music_bus:
            filters.append(f"[{voice_bus}]asplit=2[voiceout][voicesc]")
            filters.append(
                f"[{music_bus}][voicesc]sidechaincompress=threshold=0.025:ratio=8:"
                "attack=20:release=300[duckedmusic]"
            )
            final_labels.extend(["voiceout", "duckedmusic"])
        else:
            if voice_bus:
                final_labels.append(voice_bus)
            if music_bus:
                final_labels.append(music_bus)
        if sfx_bus:
            final_labels.append(sfx_bus)
        if len(final_labels) == 1:
            filters.append(f"[{final_labels[0]}]anull[aoutmix]")
        elif len(final_labels) > 1:
            filters.append(
                "".join(f"[{label}]" for label in final_labels)
                + f"amix=inputs={len(final_labels)}:duration=longest:normalize=0[aoutmix]"
            )
        if final_labels:
            filters.append(f"[aoutmix]apad=whole_dur={output_duration:.3f},atrim=duration={output_duration:.3f}[aout]")
        if has_subtitles:
            filters.append("[vout]subtitles=subtitles.srt[vsub]")

        args.extend(["-filter_complex", ";".join(filters)])
        args.extend(["-map", "[vsub]" if has_subtitles else "[vout]"])
        if final_labels:
            args.extend(["-map", "[aout]", "-c:a", "aac", "-b:a", "192k"])
        else:
            args.append("-an")
        args.extend(["-t", f"{output_duration:.3f}", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(destination)])
        result = subprocess.run(args, capture_output=True, text=True, timeout=7200, cwd=temporary)
        if result.returncode:
            message = (result.stderr or "FFmpeg render failed.")[-2000:]
            raise RenderError(message)

    probe = probe_media(destination)
    if (probe["width"], probe["height"]) != (timeline.width, timeline.height):
        raise RenderError("Rendered MP4 resolution does not match the timeline settings.")
    if abs(probe["fps"] - timeline.fps) > 0.01:
        raise RenderError("Rendered MP4 frame rate does not match the timeline settings.")
    if bool(audios) != probe["has_audio"]:
        raise RenderError("Rendered MP4 audio stream does not match the timeline audio tracks.")
    duration_delta = abs(probe["duration_seconds"] - output_duration)
    if duration_delta > 0.2:
        raise RenderError(f"Rendered MP4 duration differs from the timeline by {duration_delta:.3f}s (limit 0.2s).")
    av_sync_delta = (
        abs(probe["video_duration_seconds"] - probe["audio_duration_seconds"])
        if probe["audio_duration_seconds"] is not None else 0.0
    )
    if av_sync_delta > 0.2:
        raise RenderError(f"Rendered MP4 audio and video streams differ by {av_sync_delta:.3f}s (limit 0.2s).")

    return {
        "file_path": destination.relative_to(root).as_posix(),
        "mime_type": "video/mp4",
        "size_bytes": destination.stat().st_size,
        "total_duration_seconds": probe["duration_seconds"],
        "expected_duration_seconds": output_duration,
        "duration_delta_seconds": duration_delta,
        "av_sync_delta_seconds": av_sync_delta,
        "fps": timeline.fps,
        "width": timeline.width,
        "height": timeline.height,
        "video_clips": len(clips),
        "audio_clips": len(audios),
        "subtitles": len(getattr(timeline, "subtitle_cues", [])),
        "render_engine": "ffmpeg",
    }


def manifest_json(timeline: EditTimeline) -> str:
    return json.dumps(timeline.model_dump(), ensure_ascii=False, indent=2)
