from anime_ai.ai.story import StoryBible
from anime_ai.ai.storyboard.engine import StoryboardPlan
from anime_ai.training.evaluation import evaluate_story_bible, evaluate_storyboard


def evaluate_story(bible: StoryBible) -> dict:
    return evaluate_story_bible(bible)


def evaluate_asset(asset_type: str, content: dict) -> dict:
    if asset_type == "storyboard_plan":
        return evaluate_storyboard(StoryboardPlan.model_validate(content))
    return {"kind": asset_type, "passed": bool(content), "metrics": {"field_count": len(content)}, "warnings": []}
