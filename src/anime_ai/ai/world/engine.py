from anime_ai.ai.world.schema import WorldBible, world_from_story


def build_world_bible(bible):
    return world_from_story(bible)


def world_context_for_shot(world: WorldBible, shot, prior_shots=()) -> str:
    parts = [f"Story world: {world.title}."]
    if world.setting:
        parts.append(f"Setting: {world.setting}.")
    wanted = (shot.location or "").strip().casefold()
    location = next(
        (item for item in world.locations if str(item.get("name", "")).strip().casefold() == wanted),
        None,
    )
    if location:
        details = [location.get(key, "") for key in ("description", "atmosphere", "geography", "climate", "culture")]
        rendered = "; ".join(str(value).strip() for value in details if str(value).strip())
        parts.append(f"Location {location.get('name', shot.location)}: {rendered or 'use only its established design'}.")
    if world.climate_and_weather and not location:
        parts.append("Established climate and weather: " + "; ".join(world.climate_and_weather[:8]) + ".")
    if world.rules:
        parts.append("World rules: " + "; ".join(rule.statement for rule in world.rules[:20]) + ".")
    if world.important_objects:
        objects = [str(item.get("name", "")) for item in world.important_objects if item.get("name")]
        if objects:
            parts.append("Known important objects: " + ", ".join(objects[:20]) + ".")
    earlier = []
    for item in prior_shots:
        if hasattr(item, "model_dump"):
            data = item.model_dump()
        else:
            data = dict(item)
        label = str(data.get("shot_id", "prior shot"))
        action = str(data.get("action", "")).strip()
        prior_location = str(data.get("location", "")).strip()
        characters = ", ".join(str(name) for name in data.get("characters", []) if name)
        summary = f"{label}: {action}"
        if characters:
            summary += f" (characters: {characters})"
        if prior_location:
            summary += f" at {prior_location}"
        if action or prior_location or characters:
            earlier.append(summary)
    if earlier:
        parts.append("Continuity from earlier scenes or episodes: " + " | ".join(earlier[-3:]) + ".")
    return " ".join(parts)
