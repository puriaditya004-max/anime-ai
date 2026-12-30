from __future__ import annotations

import shutil
import subprocess
import tempfile
import mimetypes
from pathlib import Path

from anime_ai.ai.critic.media import CriticScore, critique_shot
from anime_ai.ai.storyboard.engine import StoryboardShot
from anime_ai.core.config import settings


def sample_video_frames(
    video_bytes: bytes,
    mime_type: str = "video/mp4",
    duration_seconds: float | None = None,
    *,
    sample_count: int = 3,
) -> list[bytes]:
    if not video_bytes:
        raise ValueError("Video clip is empty.")
    if sample_count < 1:
        raise ValueError("At least one video frame must be sampled.")
    binary = shutil.which(settings.ffmpeg_path)
    if not binary:
        raise RuntimeError(f"FFmpeg was not found at '{settings.ffmpeg_path}'.")
    duration = float(duration_seconds or 5.0)
    if duration <= 0:
        raise ValueError("Video duration must be positive.")

    frames = []
    with tempfile.TemporaryDirectory(prefix="anime-critic-") as temporary:
        root = Path(temporary)
        extension = mimetypes.guess_extension(mime_type.split(";", 1)[0].strip()) or ".mp4"
        source = root / f"clip{extension}"
        source.write_bytes(video_bytes)
        for index in range(sample_count):
            timestamp = duration * (index + 1) / (sample_count + 1)
            output = root / f"frame-{index + 1:03d}.png"
            result = subprocess.run(
                [binary, "-hide_banner", "-loglevel", "error", "-ss", f"{timestamp:.3f}",
                 "-i", str(source), "-frames:v", "1", "-f", "image2", str(output)],
                capture_output=True, text=True, timeout=60, check=False,
            )
            if result.returncode != 0 or not output.is_file():
                detail = (result.stderr or "FFmpeg did not produce a frame.").strip()[-1000:]
                raise RuntimeError(f"Could not sample video frame {index + 1}: {detail}")
            frames.append(output.read_bytes())
    return frames


def critique_video_clip(
    shot: StoryboardShot,
    video_bytes: bytes,
    mime_type: str = "video/mp4",
    *,
    references: list[tuple[bytes, str]] | None = None,
    world_context: str = "",
    style: str = "anime film, hand-painted 2D",
    sample_count: int = 3,
) -> CriticScore:
    try:
        frames = sample_video_frames(
            video_bytes, mime_type, shot.duration_seconds, sample_count=sample_count,
        )
        if not frames:
            raise RuntimeError("Video sampler returned no frames.")
        reports = [
            critique_shot(
                shot, frame, "image/png", references=references,
                world_context=world_context, style=style,
            )
            for frame in frames
        ]
    except Exception as exc:
        return CriticScore(
            shot_id=shot.shot_id, passed=False, score=0.0,
            checks={"video_sampling": 0.0},
            issues=[f"Video frame review failed: {type(exc).__name__}: {str(exc)[:300]}"],
            regeneration_prompt=f"Regenerate video shot {shot.shot_id}; frame sampling and review must succeed.",
            frame_count=0,
        )

    keys = set().union(*(report.checks for report in reports))
    checks = {
        key: round(min(report.checks.get(key, 0.0) for report in reports), 3)
        for key in sorted(keys)
    }
    issues = [
        f"Frame {index + 1}: {issue}"
        for index, report in enumerate(reports) for issue in report.issues
    ]
    score = round(sum(checks.values()) / max(1, len(checks)), 3)
    passed = all(report.passed for report in reports) and score >= 0.75
    if not passed and not issues:
        issues.append("One or more sampled video frames failed the section 15 visual review.")
    return CriticScore(
        shot_id=shot.shot_id, passed=passed, score=score,
        checks=checks, issues=issues,
        regeneration_prompt=(
            f"Regenerate video shot {shot.shot_id}. Correct these frame review issues: "
            f"{'; '.join(issues) or 'low visual consistency score'}. Preserve the storyboard plan."
        ),
        frame_count=len(reports),
    )
