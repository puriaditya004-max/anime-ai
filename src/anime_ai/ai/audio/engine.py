from __future__ import annotations

import math
import random
import shutil
import struct
import subprocess
import tempfile
import wave
from io import BytesIO
from pathlib import Path

from pydantic import BaseModel

from anime_ai.ai.router.media import GeneratedMedia, get_media_provider
from anime_ai.core.config import settings
from anime_ai.ai.storyboard.engine import StoryboardShot


class AudioAssetSpec(BaseModel):
    shot_id: str
    category: str
    text: str
    voice: str = "Kore"
    style: str = ""


def synthesize_dialogue(shot: StoryboardShot, voice: str = "Kore") -> tuple[GeneratedMedia, str]:
    if not shot.dialogue:
        raise ValueError("Shot has no dialogue.")
    text = " ".join(shot.dialogue)
    style = shot.emotion or "clear natural anime dialogue"
    return get_media_provider().synthesize_voice(text, voice, style), text


def generate_scene_music(shot: StoryboardShot, duration_seconds: int | None = None) -> tuple[GeneratedMedia, str]:
    mood = shot.emotion or "cinematic"
    scene = "; ".join(value for value in (
        shot.action, f"location: {shot.location}" if shot.location else "",
        f"characters: {', '.join(shot.characters)}" if shot.characters else "",
        f"sound atmosphere: {', '.join(shot.sound)}" if shot.sound else "",
    ) if value)
    prompt = (
        f"An original instrumental anime underscore for a {mood} scene. "
        f"Match the emotional energy, pacing, and acoustic atmosphere of this scene: {scene}. "
        "Keep dialogue frequencies clear, use no vocals, and end with a restrained resolve."
    )
    return get_media_provider().generate_music(prompt, duration_seconds or round(shot.duration_seconds or 30)), prompt


def measure_audio_duration(data: bytes, mime_type: str) -> float:
    if not data:
        raise ValueError("Audio output is empty.")
    if mime_type.casefold() in {"audio/wav", "audio/x-wav", "audio/wave"}:
        try:
            with wave.open(BytesIO(data), "rb") as source:
                if source.getframerate() <= 0:
                    raise ValueError("WAV sample rate is invalid.")
                duration = source.getnframes() / source.getframerate()
        except (wave.Error, EOFError) as exc:
            raise ValueError("Provider returned an invalid WAV audio asset.") from exc
    else:
        binary = shutil.which(settings.ffprobe_path)
        if not binary:
            raise RuntimeError(f"FFprobe was not found at '{settings.ffprobe_path}'.")
        with tempfile.TemporaryDirectory(prefix="anime-audio-duration-") as temporary:
            source = Path(temporary) / "audio.bin"
            source.write_bytes(data)
            result = subprocess.run(
                [binary, "-v", "error", "-show_entries", "format=duration",
                 "-of", "default=noprint_wrappers=1:nokey=1", str(source)],
                capture_output=True, text=True, timeout=60, check=False,
            )
        if result.returncode != 0:
            detail = (result.stderr or "FFprobe could not read the audio.").strip()[-500:]
            raise ValueError(detail)
        try:
            duration = float(result.stdout.strip())
        except ValueError as exc:
            raise ValueError("FFprobe did not return a numeric audio duration.") from exc
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError("Measured audio duration must be a positive finite value.")
    return duration


def _sfx_wave(description: str, duration_seconds: float = 1.2, sample_rate: int = 22050) -> bytes:
    """Create original layered procedural effects for supported common sound cues."""
    key = description.casefold()
    duration = min(5.0, max(0.2, duration_seconds))
    count = int(sample_rate * duration)
    rng = random.Random(sum(ord(char) for char in key))
    supported = {
        "rain": ("rain", "drizzle", "downpour"),
        "wind": ("wind", "breeze", "gust"),
        "water": ("water", "wave", "ocean", "surf", "river"),
        "fire": ("fire", "flame", "crackle"),
        "step": ("step", "foot", "walk", "run"),
        "metal": ("sword", "metal", "clang", "blade"),
        "impact": ("impact", "punch", "explosion", "thud", "slam"),
        "door": ("door", "gate", "creak"),
        "birds": ("bird", "chirp"),
        "magic": ("magic", "sparkle", "energy"),
        "crowd": ("crowd", "people", "cheer"),
    }
    preset = next((name for name, words in supported.items() if any(word in key for word in words)), None)
    if preset is None:
        raise ValueError(f"No original SFX recipe is registered for cue: {description[:120]}")
    drops = [0.0] * count
    if preset == "rain":
        for _ in range(max(20, int(duration * 95))):
            center = rng.randrange(count)
            amplitude = rng.uniform(0.05, 0.48)
            radius = rng.randrange(12, 65)
            for offset in range(-radius, radius + 1):
                index = center + offset
                if 0 <= index < count:
                    drops[index] += amplitude * (1 - abs(offset) / radius)

    output = BytesIO()
    with wave.open(output, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(sample_rate)
        frames = bytearray()
        low_noise = 0.0
        phase = rng.random() * math.tau
        for index in range(count):
            t = index / sample_rate
            edge = min(1.0, t / 0.08, (duration - t) / 0.14)
            envelope = max(0.0, edge)
            noise = rng.uniform(-1.0, 1.0)
            low_noise = 0.965 * low_noise + 0.035 * noise
            if preset == "rain":
                impulse = min(1.0, drops[index])
                sample = envelope * (0.2 * noise + 0.55 * impulse)
            elif preset == "wind":
                swell = 0.42 + 0.58 * (0.5 + 0.5 * math.sin(math.tau * 0.27 * t + phase))
                sample = low_noise * swell * envelope * 0.65
            elif preset == "water":
                swell = 0.15 + 0.85 * (0.5 + 0.5 * math.sin(math.tau * 0.42 * t + phase)) ** 2
                sample = (0.72 * low_noise + 0.28 * noise) * swell * envelope * 0.65
            elif preset == "fire":
                crackle = 0.75 if rng.random() > 0.997 else 0.0
                sample = (0.35 * noise + crackle) * envelope * 0.55
            elif preset == "step":
                beat = (t % 0.48) / 0.48
                thump = math.exp(-18 * beat) * math.sin(math.tau * (65 - 25 * beat) * t) if beat < 0.22 else 0.0
                sample = (0.8 * thump + 0.2 * noise * math.exp(-12 * beat)) * envelope * 0.8
            elif preset in {"metal", "impact", "door"}:
                hit = math.exp(-24 * (t % 0.9))
                base = 105 if preset == "impact" else 520 if preset == "metal" else 170
                sweep = math.sin(math.tau * (base + 90 * (1 - min(1.0, t / duration))) * t)
                scrape = low_noise if preset == "door" else 0.0
                sample = (0.68 * sweep + 0.22 * noise + 0.3 * scrape) * hit * envelope
            elif preset == "birds":
                chirp_phase = (t % 0.72) / 0.72
                chirp = math.sin(math.tau * (1300 + 550 * chirp_phase) * t) * math.sin(math.pi * chirp_phase)
                sample = (0.7 * chirp + 0.08 * noise) * envelope * 0.45
            elif preset == "magic":
                shimmer = sum(math.sin(math.tau * freq * t + phase) for freq in (740, 988, 1480)) / 3
                sample = (0.62 * shimmer + 0.16 * noise) * envelope * 0.32
            else:
                sample = (0.36 * low_noise + 0.64 * noise) * envelope * 0.42
            frames.extend(struct.pack("<h", int(max(-1, min(1, sample)) * 32767)))
        wav.writeframes(frames)
    return output.getvalue()


def generate_sound_effect(shot: StoryboardShot, description: str) -> GeneratedMedia:
    duration = min(5.0, max(0.5, (shot.duration_seconds or 3.0) / 2))
    return GeneratedMedia(
        data=_sfx_wave(description, duration),
        mime_type="audio/wav",
        provider="anime-ai-original-sfx",
        model="layered-procedural-library-v2",
        text=description,
    )
