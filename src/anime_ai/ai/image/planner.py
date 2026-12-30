from pydantic import BaseModel

from anime_ai.ai.character.engine import build_reference_pack
from anime_ai.ai.story.schema import StoryBible
from anime_ai.ai.storyboard.engine import StoryboardPlan


class ImagePrompt(BaseModel):
    shot_id: str
    prompt: str
    character_names: list[str]
    location: str
    asset_kind: str = "shot"
    entity_name: str = ""


class ImageGenerationPlan(BaseModel):
    story_title: str
    prompts: list[ImagePrompt]


def build_image_plan(
    storyboard: StoryboardPlan,
    bible: StoryBible | None = None,
    *,
    style: str = "anime film, hand-painted 2D",
) -> ImageGenerationPlan:
    prompts = []
    for shot in storyboard.shots:
        details = [
            f"Action: {shot.action}" if shot.action else "",
            f"Emotion: {shot.emotion}" if shot.emotion else "",
            f"Location: {shot.location}" if shot.location else "",
            f"Camera: {shot.camera}" if shot.camera else "",
            f"Lighting: {shot.lighting}" if shot.lighting else "",
            f"Props: {', '.join(shot.objects)}" if shot.objects else "",
            f"Style: {style}",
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
                asset_kind="shot",
            )
        )
    if bible:
        for character in bible.characters:
            pack = build_reference_pack(bible, character.name)
            for reference in pack.reference_views + pack.expression_poses:
                prompts.append(ImagePrompt(
                    shot_id="", prompt=f"{reference.prompt} Style: {style}.",
                    character_names=[character.name], location="",
                    asset_kind="character_reference", entity_name=character.name,
                ))
        for location in bible.locations:
            details = "; ".join(value for value in (
                location.description, location.atmosphere, location.geography,
                location.climate, location.culture,
            ) if value)
            prompts.append(ImagePrompt(
                shot_id="", prompt=(
                    f"Create a clean anime background plate for {location.name}. {details} "
                    f"Use the consistent visual style: {style}. No characters or text."
                ), character_names=[], location=location.name,
                asset_kind="background", entity_name=location.name,
            ))
        for item in bible.objects:
            prompts.append(ImagePrompt(
                shot_id="", prompt=(
                    f"Create a clear prop reference for {item.name}: {item.description}. "
                    f"Preserve the supplied design and use the consistent visual style: {style}. "
                    "Plain background, no text or watermark."
                ), character_names=[], location="",
                asset_kind="prop", entity_name=item.name,
            ))
    return ImageGenerationPlan(story_title=storyboard.story_title, prompts=prompts)
