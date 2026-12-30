from pydantic import BaseModel

from anime_ai.ai.character.engine import build_reference_pack
from anime_ai.ai.router.media import GeneratedMedia, get_media_provider
from anime_ai.ai.story.schema import StoryBible
from anime_ai.ai.storyboard.engine import StoryboardShot


class GeneratedShotImage(BaseModel):
    shot_id: str
    mime_type: str
    provider: str
    model: str
    prompt: str


def shot_image_prompt(
    shot: StoryboardShot,
    style: str = "anime",
    identity_notes: list[str] | None = None,
    prompt_override: str | None = None,
    world_context: str = "",
) -> str:
    if prompt_override:
        return prompt_override + (f" World continuity context: {world_context}" if world_context else "")
    details = [
        f"Action: {shot.action}",
        f"Emotion: {shot.emotion}" if shot.emotion else "",
        f"Location: {shot.location}" if shot.location else "",
        f"Camera: {shot.camera}" if shot.camera else "",
        f"Lighting: {shot.lighting}" if shot.lighting else "",
        f"Style: {style}",
    ]
    cast = ", ".join(shot.characters) or "no visible character specified"
    identities = " ".join(identity_notes or [])
    world = f"World continuity context: {world_context}. " if world_context else ""
    return (
        "Create one original anime production frame for this shot. Keep character identity "
        "consistent with supplied reference images and known identity notes. Do not add plot facts or text. "
        f"Characters: {cast}. Character identity notes: {identities}. {world}"
        + " ".join(value for value in details if value)
    )


def generate_shot_image(
    shot: StoryboardShot,
    *,
    references: list[tuple[bytes, str]] | None = None,
    style: str = "anime",
    identity_notes: list[str] | None = None,
    prompt_override: str | None = None,
    world_context: str = "",
) -> tuple[GeneratedMedia, str]:
    prompt = shot_image_prompt(shot, style, identity_notes, prompt_override, world_context)
    return get_media_provider().generate_image(prompt, references), prompt


def generate_character_reference(
    bible: StoryBible,
    character_name: str,
    label: str,
) -> tuple[GeneratedMedia, str]:
    pack = build_reference_pack(bible, character_name)
    prompts = pack.reference_views + pack.expression_poses
    selected = next((item for item in prompts if item.label.casefold() == label.casefold()), None)
    if selected is None:
        raise KeyError(label)
    prompt = (
        selected.prompt
        + " Draw a clean, single-character production reference on a plain background. "
        "Keep all other characters out of frame. Do not add text or watermark."
    )
    return get_media_provider().generate_image(prompt), prompt
