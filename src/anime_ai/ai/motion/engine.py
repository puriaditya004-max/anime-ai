from anime_ai.ai.motion.planner import build_motion_plan
from anime_ai.ai.router.media import GeneratedMedia, get_media_provider
from anime_ai.ai.storyboard.engine import StoryboardPlan, StoryboardShot


def motion_prompt(
    shot: StoryboardShot,
    *,
    style: str = "anime film, hand-painted 2D",
    correction_notes: str = "",
    world_context: str = "",
) -> str:
    duration = max(3, min(15, round(shot.duration_seconds or 5)))
    plan = build_motion_plan(StoryboardPlan(story_title="", shots=[shot])).shots[0]
    character = "; ".join(plan.character_motion) or "no character motion is planned"
    environment = "; ".join(plan.environment_motion) or (
        "background motion remains subtle and does not alter story facts"
    )
    correction = f" Correct these review notes: {correction_notes}." if correction_notes else ""
    continuity = f" World continuity: {world_context}." if world_context else ""
    return (
        f"Animate this original anime shot for {duration} seconds. Action: {shot.action}. "
        f"Character motion: {character}. Emotion: {shot.emotion or 'as planned'}. "
        f"Camera motion: {plan.camera_motion or 'steady cinematic framing'}. "
        f"Environment motion: {environment}. Visual style: {style}. "
        "Preserve reference character identity, clothing, props, location, and composition. "
        f"Create no dialogue or extra characters.{continuity}{correction}"
    )


def generate_motion_clip(
    shot: StoryboardShot,
    *,
    reference_image: tuple[bytes, str] | None = None,
    references: list[tuple[bytes, str]] | None = None,
    style: str = "anime film, hand-painted 2D",
    correction_notes: str = "",
    world_context: str = "",
) -> tuple[GeneratedMedia, str]:
    refs = list(references or [])
    if reference_image and reference_image not in refs:
        refs.insert(0, reference_image)
    prompt = motion_prompt(
        shot, style=style, correction_notes=correction_notes, world_context=world_context,
    )
    duration = max(3, min(15, round(shot.duration_seconds or 5)))
    return get_media_provider().generate_video(prompt, duration, refs), prompt
