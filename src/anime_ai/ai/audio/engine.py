from __future__ import annotations

import math
import random
import struct
import wave
from io import BytesIO

from pydantic import BaseModel

from anime_ai.ai.router.media import GeneratedMedia, get_media_provider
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
    prompt = (
        f"An original instrumental anime underscore for a {mood} scene. "
        f"Scene context: {shot.action}. Use a clear beginning and restrained ending."
    )
    return get_media_provider().generate_music(prompt, duration_seconds or round(shot.duration_seconds or 30)), prompt


def _sfx_wave(description: str, duration_seconds: float = 1.2, sample_rate: int = 22050) -> bytes:
    """Small procedural sound-effects fallback for common cues; it does not create music."""
    key = description.casefold()
    duration = min(5.0, max(0.2, duration_seconds))
    count = int(sample_rate * duration)
    rng = random.Random(sum(ord(char) for char in key))
    output = BytesIO()
    with wave.open(output, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(sample_rate)
        frames = bytearray()
        for index in range(count):
            t = index / sample_rate
            envelope = math.sin(math.pi * min(1.0, t / duration)) ** 1.5
            noise = rng.uniform(-1.0, 1.0)
            if any(word in key for word in ("rain", "wind", "crowd", "birds", "fire")):
                sample = noise * envelope * (0.28 if "rain" in key else 0.18)
            elif any(word in key for word in ("foot", "step", "door", "punch", "explosion", "sword", "magic")):
                sweep = math.sin(2 * math.pi * (90 + 160 * (1 - t / duration)) * t)
                sample = (0.68 * sweep + 0.32 * noise) * envelope
            else:
                sample = noise * envelope * 0.2
            frames.extend(struct.pack("<h", int(max(-1, min(1, sample)) * 32767)))
        wav.writeframes(frames)
    return output.getvalue()


def generate_sound_effect(shot: StoryboardShot, description: str) -> GeneratedMedia:
    duration = min(5.0, max(0.5, (shot.duration_seconds or 3.0) / 2))
    return GeneratedMedia(
        data=_sfx_wave(description, duration),
        mime_type="audio/wav",
        provider="procedural-sfx",
        model="noise-sweep-v1",
        text=description,
    )
