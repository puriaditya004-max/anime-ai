from pydantic import BaseModel

from anime_ai.ai.storyboard.engine import StoryboardPlan


class ImagePrompt(BaseModel):
    shot_id: str
    prompt: str
    character_names: list[str]
    location: str


class ImageGenerationPlan(BaseModel):
    story_title: str
    prompts: list[ImagePrompt]


def build_image_plan(storyboard: StoryboardPlan) -> ImageGenerationPlan:
    prompts = []
    for shot in storyboard.shots:
        details = [
            f"Action: {shot.action}" if shot.action else "",
            f"Emotion: {shot.emotion}" if shot.emotion else "",
            f"Location: {shot.location}" if shot.location else "",
            f"Camera: {shot.camera}" if shot.camera else "",
            f"Lighting: {shot.lighting}" if shot.lighting else "",
        ]
        prompt = (
            "Create one anime storyboard frame. Preserve the supplied character identities "
            "and use only the details below; leave unspecified visual details open. "
            + " ".join(part for part in details if part)
        )
        prompts.append(
            ImagePrompt(
                shot_id=shot.shot_id,
                prompt=prompt,
                character_names=shot.characters,
                location=shot.location,
            )
        )
    return ImageGenerationPlan(story_title=storyboard.story_title, prompts=prompts)