import json
import math
from collections import Counter

from pydantic import BaseModel, Field

from anime_ai.ai.router import LLMAdapter, LLMError, get_llm
from anime_ai.ai.story.schema import StoryBible


class PlannedScene(BaseModel):
    scene_number: int
    event_order: int
    chapter: str = ""
    time_marker: str = ""
    summary: str
    characters: list[str] = Field(default_factory=list)
    location: str = ""
    emotion: str = ""
    dialogue: list[str] = Field(default_factory=list)
    dialogue_speakers: list[str] = Field(default_factory=list)
    duration_seconds: float = 45.0


class PlannedEpisode(BaseModel):
    episode_number: int
    title: str
    scenes: list[PlannedScene] = Field(default_factory=list)


class EpisodePlan(BaseModel):
    story_title: str
    episodes: list[PlannedEpisode] = Field(default_factory=list)


def plan_episodes(bible: StoryBible, events_per_episode: int = 5) -> EpisodePlan:
    if events_per_episode < 1:
        raise ValueError("events_per_episode must be at least 1.")
    events = sorted(bible.events, key=lambda event: event.order)
    episodes = []
    for start in range(0, len(events), events_per_episode):
        group = events[start : start + events_per_episode]
        number = len(episodes) + 1
        scenes = []
        for index, event in enumerate(group, 1):
            scenes.append(PlannedScene(
                scene_number=index,
                event_order=event.order,
                chapter=event.chapter,
                time_marker=event.time_marker,
                summary=event.summary,
                characters=event.characters,
                location=event.location,
                emotion=event.emotion,
                dialogue=[line.text for line in event.dialogue],
                dialogue_speakers=[line.speaker for line in event.dialogue],
            ))
        chapter = next((event.chapter for event in group if event.chapter), "")
        episodes.append(PlannedEpisode(episode_number=number, title=chapter or f"Episode {number}", scenes=scenes))
    return EpisodePlan(story_title=bible.title, episodes=episodes)


def plan_episodes_with_ai(
    bible: StoryBible,
    events_per_episode: int = 5,
    *,
    llm: LLMAdapter | None = None,
) -> EpisodePlan:
    if events_per_episode < 1:
        raise ValueError("events_per_episode must be at least 1.")
    story_data = {
        "title": bible.title,
        "summary": bible.summary,
        "characters": [character.name for character in bible.characters],
        "events": [event.model_dump() for event in sorted(bible.events, key=lambda item: item.order)],
    }
    prompt = (
        "Create a season, episode, and scene plan from this story data. "
        f"Use at most {events_per_episode} scenes per episode. Include every event exactly once, "
        "preserve event_order and causality, and do not invent characters, locations, or dialogue. "
        "Copy supplied dialogue and speakers verbatim when available. Keep events in chronological order. "
        "Give each scene a positive duration_seconds value.\n\n"
        + json.dumps(story_data, ensure_ascii=False)
    )
    plan = (llm or get_llm()).generate_structured(
        prompt, EpisodePlan,
        system="You are an anime director. Preserve all supplied story facts and event causality.",
        temperature=0.2,
    )
    expected = [event.order for event in bible.events]
    used = [scene.event_order for episode in plan.episodes for scene in episode.scenes]
    if Counter(used) != Counter(expected):
        raise LLMError("Episode plan must include every supplied event exactly once.")
    if any(len(episode.scenes) > events_per_episode for episode in plan.episodes):
        raise LLMError("Episode plan exceeded the requested scene limit.")
    if used != sorted(expected):
        raise LLMError("Episode plan changed the story event order.")
    by_order = {event.order: event for event in bible.events}
    for episode in plan.episodes:
        for scene in episode.scenes:
            event = by_order[scene.event_order]
            if not math.isfinite(scene.duration_seconds) or scene.duration_seconds <= 0:
                raise LLMError("Episode plan scenes need positive finite durations.")
            if not scene.dialogue and event.dialogue:
                scene.dialogue = [line.text for line in event.dialogue]
                scene.dialogue_speakers = [line.speaker for line in event.dialogue]
            if not scene.location:
                scene.location = event.location
            if not scene.characters:
                scene.characters = event.characters
    return plan
