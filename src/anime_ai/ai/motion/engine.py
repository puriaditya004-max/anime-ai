from anime_ai.ai.router.media import GeneratedMedia, get_media_provider
from anime_ai.ai.storyboard.engine import StoryboardShot


def motion_prompt(shot: StoryboardShot) -> str:
    duration = max(3, min(15, round(shot.duration_seconds or 5)))
    environment = []
    if "rain" in (shot.action + " " + shot.sound).casefold():
        environment.append("rain moves naturally through the frame")
    if "wind" in (shot.action + " " + shot.sound).casefold():
        environment.append("hair, fabric, and foliage respond subtly to wind")
    if not environment:
        environment.append("background motion remains subtle and does not alter story facts")
    return (
        f"Animate this anime shot for {duration} seconds. Action: {shot.action}. "
        f"Characters: {', '.join(shot.characters)}. Emotion: {shot.emotion}. "
        f"Camera motion: {shot.camera or 'steady cinematic framing'}. "
        f"Environment: {'; '.join(environment)}. Preserve reference character identity, "
        "clothing, props, location, and composition. Create no dialogue or extra characters."
    )


def generate_motion_clip(
    shot: StoryboardShot,
    *,
    reference_image: tuple[bytes, str] | None = None,
) -> tuple[GeneratedMedia, str]:
    refs = [reference_image] if reference_image else []
    prompt = motion_prompt(shot)
    duration = round(shot.duration_seconds or 5)
    return get_media_provider().generate_video(prompt, duration, refs), prompt
