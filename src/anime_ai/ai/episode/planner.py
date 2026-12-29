import json
from collections import Counter

from pydantic import BaseModel

from anime_ai.ai.router import LLMAdapter, LLMError, get_llm
from anime_ai.ai.story.schema import StoryBible


class PlannedScene(BaseModel):
    scene_number: int
    event_order: int
    chapter: str
    summary: str
    characters: list[str]
    location: str
    emotion: str


class PlannedEpisode(BaseModel):
    episode_number: int
    title: str
    scenes: list[PlannedScene]


class EpisodePlan(BaseModel):
    story_title: str
    episodes: list[PlannedEpisode]


def plan_episodes(bible: StoryBible, events_per_episode: int = 5) -> EpisodePlan:
    if events_per_episode < 1:
        raise ValueError("events_per_episode kam se kam 1 hona chahiye.")
    events = sorted(bible.events, key=lambda event: event.order)
    episodes = []
    for start in range(0, len(events), events_per_episode):
        episode_events = events[start : start + events_per_episode]
        number = len(episodes) + 1
        scenes = [
            PlannedScene(
                scene_number=index,
                event_order=event.order,
                chapter=event.chapter,
                summary=event.summary,
                characters=event.characters,
                location=event.location,
                emotion=event.emotion,
            )
            for index, event in enumerate(episode_events, 1)
        ]
        chapter = next((event.chapter for event in episode_events if event.chapter), "")
        episodes.append(
            PlannedEpisode(
                episode_number=number,
                title=chapter or f"Episode {number}",
                scenes=scenes,
            )
        )
    return EpisodePlan(story_title=bible.title, episodes=episodes)


def plan_episodes_with_ai(
    bible: StoryBible,
    events_per_episode: int = 5,
    *,
    llm: LLMAdapter | None = None,
) -> EpisodePlan:
    if events_per_episode < 1:
        raise ValueError("events_per_episode kam se kam 1 hona chahiye.")
    story_data = {
        "title": bible.title,
        "summary": bible.summary,
        "characters": [character.name for character in bible.characters],
        "events": [event.model_dump() for event in sorted(bible.events, key=lambda e: e.order)],
    }
    prompt = (
        "Create an episode and scene plan from this story data. "
        f"Use at most {events_per_episode} scenes per episode. "
        "Include every supplied event exactly once, preserve event_order, and do not invent "
        "events, characters, locations, or dialogue. Scene summaries may be shortened but "
        "must preserve the event meaning. Return only the requested structured plan.\n\n"
        + json.dumps(story_data, ensure_ascii=False)
    )
    plan = (llm or get_llm()).generate_structured(
        prompt,
        EpisodePlan,
        system="You are an anime episode planner. Preserve story causality and use only supplied facts.",
        temperature=0.2,
    )
    expected = [event.order for event in bible.events]
    used = [scene.event_order for episode in plan.episodes for scene in episode.scenes]
    if Counter(used) != Counter(expected):
        raise LLMError("Episode plan ne har event ko exactly once include nahi kiya.")
    if any(len(episode.scenes) > events_per_episode for episode in plan.episodes):
        raise LLMError("Episode plan me requested limit se zyada scenes hain.")
    return plan