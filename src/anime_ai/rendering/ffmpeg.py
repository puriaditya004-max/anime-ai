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


def _write_srt(timeline: EditTimeline, path: Path) -> None:
    rows = []
    for index, cue in enumerate(getattr(timeline, "subtitle_cues", []), 1):
        rows.extend([
            str(index),
            f"{_srt_time(cue.start_seconds)} --> {_srt_time(cue.end_seconds)}",
            cue.text.replace("\n", " ").strip(),
            "",
        ])
    path.write_text("\n".join(rows), encoding="utf-8")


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
    videos = [_within_storage(clip.media_path) for clip in clips]
    audio_clips = [clip for clip in getattr(timeline, "audio_clips", []) if clip.media_path]
    audios = [_within_storage(clip.media_path) for clip in audio_clips]
    root = Path(settings.storage_dir).resolve()
    render_dir = root / "renders"
    render_dir.mkdir(parents=True, exist_ok=True)
    destination = Path(output_path).resolve() if output_path else render_dir / f"{uuid4().hex}.mp4"
    if root not in destination.parents:
        raise RenderError("Render output must stay inside configured storage.")
    destination.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="anime-render-") as temporary:
        srt_path = Path(temporary) / "subtitles.srt"
        _write_srt(timeline, srt_path)
        args = [binary, "-y", "-hide_banner", "-loglevel", "error"]
        for path in videos + audios:
            args.extend(["-i", str(path)])
        has_subtitles = bool(getattr(timeline, "subtitle_cues", []))
        filters = []
        for index, clip in enumerate(clips):
            duration = max(0.1, float(clip.duration_seconds))
            fade_in = min(float(getattr(clip, "fade_in_seconds", 0)), duration / 2)
            fade_out = min(float(getattr(clip, "fade_out_seconds", 0)), duration / 2)
            video_filter = (
                f"[{index}:v]trim=duration={duration:.3f},setpts=PTS-STARTPTS,"
                f"fps={max(1, int(timeline.fps))},scale={timeline.width}:{timeline.height}:force_original_aspect_ratio=decrease,"
                f"pad={timeline.width}:{timeline.height}:(ow-iw)/2:(oh-ih)/2,setsar=1,format=yuv420p"
            )
            if clip.transition == "fade" and not fade_in:
                fade_in = min(0.35, duration / 2)
            grade = {"warm": "colorbalance=rs=0.05:gs=0.01:bs=-0.04", "cool": "colorbalance=rs=-0.04:gs=0.00:bs=0.05", "cinematic": "eq=contrast=1.08:saturation=1.12"}.get(timeline.color_grade.casefold())
            if grade:
                video_filter += f",{grade}"
            if clip.transition not in {"cut", "fade"}:
                raise RenderError(f"Unsupported transition: {clip.transition}")
            if fade_in:
                video_filter += f",fade=t=in:st=0:d={fade_in:.3f}"
            if fade_out:
                video_filter += f",fade=t=out:st={max(0, duration-fade_out):.3f}:d={fade_out:.3f}"
            filters.append(video_filter + f"[v{index}]")
        video_labels = "".join(f"[v{index}]" for index in range(len(clips)))
        filters.append(f"{video_labels}concat=n={len(clips)}:v=1:a=0[vout]")

        audio_groups = {"voice": [], "music": [], "sfx": []}
        for offset, clip in enumerate(audio_clips):
            input_index = len(videos) + offset
            delay = max(0, round(float(clip.start_seconds) * 1000))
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
            filters.append(f"[{final_labels[0]}]anull[aout]")
        elif len(final_labels) > 1:
            filters.append(
                "".join(f"[{label}]" for label in final_labels)
                + f"amix=inputs={len(final_labels)}:duration=longest:normalize=0[aout]"
            )
        if has_subtitles:
            filters.append("[vout]subtitles=subtitles.srt[vsub]")

        args.extend(["-filter_complex", ";".join(filters)])
        args.extend(["-map", "[vsub]" if has_subtitles else "[vout]"])
        if final_labels:
            args.extend(["-map", "[aout]", "-c:a", "aac", "-b:a", "192k"])
        else:
            args.append("-an")
        args.extend(["-c:v", "libx264", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(destination)])
        result = subprocess.run(args, capture_output=True, text=True, timeout=7200, cwd=temporary)
        if result.returncode:
            message = (result.stderr or "FFmpeg render failed.")[-2000:]
            raise RenderError(message)

    return {
        "file_path": destination.relative_to(root).as_posix(),
        "mime_type": "video/mp4",
        "size_bytes": destination.stat().st_size,
        "total_duration_seconds": timeline.total_duration_seconds,
        "fps": timeline.fps,
        "video_clips": len(clips),
        "audio_clips": len(audios),
        "subtitles": len(getattr(timeline, "subtitle_cues", [])),
        "render_engine": "ffmpeg",
    }


def manifest_json(timeline: EditTimeline) -> str:
    return json.dumps(timeline.model_dump(), ensure_ascii=False, indent=2)
