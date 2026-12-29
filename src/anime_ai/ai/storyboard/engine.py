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


def _split_long_shots(shots: list[StoryboardShot], max_duration: float = 15.0) -> list[StoryboardShot]:
    if max_duration <= 0:
        raise ValueError("Maximum shot duration must be positive.")
    expanded = []
    for shot in shots:
        duration = shot.duration_seconds
        if duration is None or duration <= max_duration:
            expanded.append(shot)
            continue
        count = math.ceil(duration / max_duration)
        elapsed = 0.0
        for index in range(count):
            segment_duration = min(max_duration, duration - elapsed)
            segment_action = shot.action
            if index:
                segment_action = f"{shot.action} Continue the same action and continuity as the previous segment."
            expanded.append(shot.model_copy(update={
                "shot_id": shot.shot_id if index == 0 else f"{shot.shot_id}-P{index + 1:02d}",
                "action": segment_action,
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
        "Every scene needs at least one shot. Use only supplied characters, locations, events, "
        "dialogue, and emotions. Never invent dialogue or sound. Assign camera, lighting, duration, "
        "and sound cues where they follow from the scene. Give each shot a unique shot_id.\n\n"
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
    scenes = {
        (episode.episode_number, scene.scene_number): scene
        for episode in episode_plan.episodes for scene in episode.scenes
    }
    for shot in result.shots:
        scene = scenes[(shot.episode_number, shot.scene_number)]
        if not shot.dialogue:
            shot.dialogue = scene.dialogue
            shot.dialogue_speakers = scene.dialogue_speakers
        if not shot.characters:
            shot.characters = scene.characters
        if not shot.location:
            shot.location = scene.location
        if not shot.action:
            shot.action = scene.summary
    return result.model_copy(update={"shots": _split_long_shots(result.shots)})
