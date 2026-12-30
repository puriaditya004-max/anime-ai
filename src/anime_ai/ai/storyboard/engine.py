import json
import math

from pydantic import BaseModel, Field

from anime_ai.ai.episode.planner import EpisodePlan
from anime_ai.ai.router import LLMAdapter, LLMError, get_llm


class StoryboardShot(BaseModel):
    shot_id: str
    episode_number: int
    scene_number: int
    characters: list[str] = Field(default_factory=list)
    objects: list[str] = Field(default_factory=list)
    location: str = ""
    action: str = ""
    emotion: str = ""
    camera: str | None = None
    lighting: str | None = None
    duration_seconds: float | None = None
    dialogue: list[str] = Field(default_factory=list)
    dialogue_speakers: list[str] = Field(default_factory=list)
    sound: list[str] = Field(default_factory=list)


class StoryboardPlan(BaseModel):
    story_title: str
    shots: list[StoryboardShot] = Field(default_factory=list)


def dialogue_speaker(shot: StoryboardShot, index: int) -> str:
    if 0 <= index < len(shot.dialogue_speakers):
        speaker = shot.dialogue_speakers[index].strip()
        if speaker:
            return speaker
    if shot.characters:
        return shot.characters[min(index, len(shot.characters) - 1)]
    return ""


_DEFAULT_CAMERAS = (
    "wide establishing shot",
    "medium shot",
    "close-up",
    "over-the-shoulder shot",
    "tracking shot",
)


def _default_lighting(emotion: str) -> str:
    mood = emotion.casefold()
    if any(word in mood for word in ("joy", "happy", "hope", "warm")):
        return "warm soft cinematic lighting"
    if any(word in mood for word in ("tense", "fear", "sad", "anger", "danger")):
        return "cool directional cinematic lighting"
    return "natural cinematic lighting"


def _split_long_shots(shots: list[StoryboardShot], max_duration: float = 10.0) -> list[StoryboardShot]:
    if max_duration <= 0:
        raise ValueError("Maximum shot duration must be positive.")
    expanded = []
    for shot_index, shot in enumerate(shots):
        duration = shot.duration_seconds if shot.duration_seconds is not None else 5.0
        if not math.isfinite(duration) or duration <= 0:
            raise LLMError(f"Shot {shot.shot_id} must have a positive finite duration.")
        segment_count = max(1, math.ceil(duration / max_duration))
        base_duration = duration / segment_count
        elapsed = 0.0
        for index in range(segment_count):
            segment_duration = duration - elapsed if index == segment_count - 1 else base_duration
            segment_action = shot.action
            if index:
                segment_action = f"{shot.action} Continue the same action and continuity as the previous shot."
            expanded.append(shot.model_copy(update={
                "shot_id": shot.shot_id if index == 0 else f"{shot.shot_id}-P{index + 1:02d}",
                "action": segment_action,
                "camera": shot.camera or _DEFAULT_CAMERAS[(shot_index + index) % len(_DEFAULT_CAMERAS)],
                "lighting": shot.lighting or _default_lighting(shot.emotion),
                "duration_seconds": segment_duration,
                "dialogue": shot.dialogue if index == 0 else [],
                "dialogue_speakers": shot.dialogue_speakers if index == 0 else [],
            }))
            elapsed += segment_duration
    ids = [shot.shot_id for shot in expanded]
    if len(ids) != len(set(ids)):
        raise LLMError("Long-shot splitting produced duplicate shot IDs.")
    return expanded

def build_storyboard(episode_plan: EpisodePlan) -> StoryboardPlan:
    shots = []
    for episode in episode_plan.episodes:
        for scene in episode.scenes:
            shots.append(StoryboardShot(
                shot_id=f"E{episode.episode_number:02d}-S{scene.scene_number:02d}-SH01",
                episode_number=episode.episode_number,
                scene_number=scene.scene_number,
                characters=scene.characters,
                location=scene.location,
                action=scene.summary,
                emotion=scene.emotion,
                duration_seconds=scene.duration_seconds,
                dialogue=scene.dialogue,
                dialogue_speakers=scene.dialogue_speakers,
            ))
    return StoryboardPlan(story_title=episode_plan.story_title, shots=_split_long_shots(shots))


def build_storyboard_with_ai(episode_plan: EpisodePlan, *, llm: LLMAdapter | None = None) -> StoryboardPlan:
    prompt = (
        "Create a storyboard shot list for the supplied episode and scene plan. "
        "Every scene needs at least one shot. When a scene is longer than 10 seconds, "
        "split it into shots between 3 and 10 seconds whose durations sum to the scene duration. "
        "Use only supplied characters, locations, events, dialogue, and emotions. Never invent dialogue. "
        "Copy each supplied dialogue line exactly once and keep its speaker aligned. "
        "Assign camera and lighting to every shot. Add sound cues only when supported by the scene; "
        "use an empty list when no cue is supported. Give every shot a unique shot_id.\n\n"
        + json.dumps(episode_plan.model_dump(), ensure_ascii=False)
    )
    result = (llm or get_llm()).generate_structured(
        prompt, StoryboardPlan,
        system="You are an anime storyboard artist. Keep every shot traceable to a supplied scene.",
        temperature=0.2,
    )
    expected = {
        (episode.episode_number, scene.scene_number)
        for episode in episode_plan.episodes for scene in episode.scenes
    }
    actual = {(shot.episode_number, shot.scene_number) for shot in result.shots}
    ids = [shot.shot_id for shot in result.shots]
    if not expected.issubset(actual) or actual - expected:
        raise LLMError("Storyboard scene references do not match the episode plan.")
    if len(ids) != len(set(ids)):
        raise LLMError("Storyboard contains duplicate shot IDs.")

    by_scene = {}
    for shot in result.shots:
        by_scene.setdefault((shot.episode_number, shot.scene_number), []).append(shot)

    normalized = []
    for episode in episode_plan.episodes:
        for scene in episode.scenes:
            key = (episode.episode_number, scene.scene_number)
            scene_shots = by_scene.get(key, [])
            if not scene_shots:
                raise LLMError("Storyboard omitted a scene from the episode plan.")
            target_duration = float(scene.duration_seconds)
            if not math.isfinite(target_duration) or target_duration <= 0:
                raise LLMError("Scene duration must be a positive finite number.")
            weights = [
                shot.duration_seconds
                if shot.duration_seconds is not None
                and math.isfinite(shot.duration_seconds)
                and shot.duration_seconds > 0
                else 1.0
                for shot in scene_shots
            ]
            total_weight = sum(weights)
            dialogue_by_shot = [[] for _ in scene_shots]
            speakers_by_shot = [[] for _ in scene_shots]
            for line_index, line in enumerate(scene.dialogue):
                shot_index = min(
                    len(scene_shots) - 1,
                    (line_index * len(scene_shots)) // max(1, len(scene.dialogue)),
                )
                dialogue_by_shot[shot_index].append(line)
                speaker = scene.dialogue_speakers[line_index] if line_index < len(scene.dialogue_speakers) else ""
                speakers_by_shot[shot_index].append(speaker)

            for index, shot in enumerate(scene_shots):
                normalized.append(shot.model_copy(update={
                    "characters": scene.characters,
                    "location": scene.location,
                    "action": shot.action.strip() or scene.summary,
                    "emotion": shot.emotion or scene.emotion,
                    "duration_seconds": target_duration * weights[index] / total_weight,
                    "dialogue": dialogue_by_shot[index],
                    "dialogue_speakers": speakers_by_shot[index],
                }))

    shots = _split_long_shots(normalized, max_duration=10.0)
    return StoryboardPlan(story_title=episode_plan.story_title, shots=shots)
