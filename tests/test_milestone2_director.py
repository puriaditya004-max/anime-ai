import logging

import pytest

from anime_ai.ai.director.engine import create_director_package
from anime_ai.ai.episode.planner import EpisodePlan, PlannedEpisode, PlannedScene
from anime_ai.ai.router import LLMAdapter, LLMError
from anime_ai.ai.story.schema import Character, DialogueLine, Event, StoryBible
from anime_ai.ai.storyboard.engine import StoryboardPlan, StoryboardShot, build_storyboard, build_storyboard_with_ai


class ScriptedLLM(LLMAdapter):
    name = "fake"
    model = "fake-model"

    def __init__(self, responses):
        self.responses = responses
        self.schemas = []
        self.prompts = []

    def generate_text(self, prompt, *, system=None, temperature=0.7):
        raise AssertionError("This test only expects structured planner calls.")

    def generate_structured(self, prompt, schema, *, system=None, temperature=0.2):
        self.schemas.append(schema)
        self.prompts.append(prompt)
        response = self.responses[schema]
        if isinstance(response, Exception):
            raise response
        return response


def make_bible():
    return StoryBible(
        title="The Blade of Kage",
        summary="Ayan finds a sword with help from Ryu.",
        genre="fantasy",
        characters=[Character(name="Ayan"), Character(name="Ryu")],
        events=[Event(
            order=1,
            chapter="Chapter 1",
            summary="Ayan finds the sword at Ashiro.",
            characters=["Ayan", "Ryu"],
            location="Ashiro",
            emotion="tense",
            dialogue=[
                DialogueLine(speaker="Ryu", text="I found it."),
                DialogueLine(speaker="Ayan", text="Keep it safe."),
            ],
        )],
    )


def make_episode_plan(title="AI episode"):
    return EpisodePlan(
        story_title="The Blade of Kage",
        episodes=[PlannedEpisode(
            episode_number=1,
            title=title,
            scenes=[PlannedScene(
                scene_number=1,
                event_order=1,
                summary="Ayan finds the sword at Ashiro.",
                characters=["Ayan", "Ryu"],
                location="Ashiro",
                emotion="tense",
                dialogue=["I found it.", "Keep it safe."],
                dialogue_speakers=["Ryu", "Ayan"],
                duration_seconds=45,
            )],
        )],
    )


def make_storyboard(duration=45, *, dialogue=None, shot_count=1):
    return StoryboardPlan(
        story_title="The Blade of Kage",
        shots=[StoryboardShot(
            shot_id=f"ai-shot-{index + 1}",
            episode_number=1,
            scene_number=1,
            characters=["Ayan", "Ryu"],
            location="Ashiro",
            action=f"Ayan searches the valley, composition {index + 1}.",
            emotion="tense",
            camera="wide establishing" if index == 0 else "close framing",
            lighting="cool dawn light",
            duration_seconds=duration,
            dialogue=(dialogue or []) if index == 0 else [],
            dialogue_speakers=["Ryu", "Ayan"] if index == 0 and dialogue else [],
            sound=["wind"] if index == 0 else [],
        ) for index in range(shot_count)],
    )


def assert_shots_cover_scene(shots, duration=45):
    assert shots
    assert all(3 <= shot.duration_seconds <= 10 for shot in shots)
    assert sum(shot.duration_seconds for shot in shots) == pytest.approx(duration)
    assert all(shot.camera and shot.lighting for shot in shots)
    assert len({shot.shot_id for shot in shots}) == len(shots)


def test_rule_storyboard_creates_shots_in_three_to_ten_second_range():
    storyboard = build_storyboard(make_episode_plan())
    assert_shots_cover_scene(storyboard.shots)
    assert len(storyboard.shots) >= 5


def test_ai_storyboard_preserves_scene_duration_and_source_dialogue():
    plan = make_episode_plan()
    llm = ScriptedLLM({StoryboardPlan: make_storyboard(20, dialogue=["Invented line."], shot_count=2)})

    storyboard = build_storyboard_with_ai(plan, llm=llm)

    assert_shots_cover_scene(storyboard.shots)
    assert [line for shot in storyboard.shots for line in shot.dialogue] == ["I found it.", "Keep it safe."]
    assert [speaker for shot in storyboard.shots for speaker in shot.dialogue_speakers] == ["Ryu", "Ayan"]
    assert "between 3 and 10 seconds" in llm.prompts[0]
    assert "scene duration" in llm.prompts[0].casefold()


def test_full_director_package_uses_ai_episode_and_storyboard_planners():
    episode_plan = make_episode_plan()
    llm = ScriptedLLM({
        EpisodePlan: episode_plan,
        StoryboardPlan: make_storyboard(dialogue=["model dialogue ignored for canonical source"]),
    })

    package = create_director_package(make_bible(), llm=llm)

    assert llm.schemas == [EpisodePlan, StoryboardPlan]
    assert package.episode_plan.episodes[0].title == "AI episode"
    assert_shots_cover_scene(package.storyboard.shots)


@pytest.mark.parametrize("failed_schema", [EpisodePlan, StoryboardPlan])
def test_full_director_package_logs_rule_fallbacks(caplog, failed_schema):
    episode_plan = make_episode_plan()
    storyboard = make_storyboard(dialogue=["I found it.", "Keep it safe."])
    llm = ScriptedLLM({
        EpisodePlan: LLMError("fake episode planner failure") if failed_schema is EpisodePlan else episode_plan,
        StoryboardPlan: LLMError("fake storyboard planner failure") if failed_schema is StoryboardPlan else storyboard,
    })
    caplog.set_level(logging.WARNING, logger="anime_ai.ai.director.engine")

    package = create_director_package(make_bible(), llm=llm)

    assert_shots_cover_scene(package.storyboard.shots)
    expected = "AI episode planner failed" if failed_schema is EpisodePlan else "AI storyboard planner failed"
    assert expected in caplog.text
    if failed_schema is EpisodePlan:
        assert package.episode_plan.episodes[0].title == "Chapter 1"
    else:
        assert package.storyboard.shots[0].shot_id == "E01-S01-SH01"