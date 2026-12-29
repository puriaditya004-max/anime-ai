from anime_ai.ai.story.parser import check_bible
from anime_ai.ai.story.schema import StoryBible


def check_continuity(bible: StoryBible) -> dict:
    warnings = check_bible(bible)
    known_locations = {
        location.name.strip().casefold()
        for location in bible.locations
    }
    location_warnings = []
    for event in bible.events:
        if event.location and event.location.strip().casefold() not in known_locations:
            location_warnings.append(
                f"Event {event.order} uses location '{event.location}' absent from the Story Bible."
            )
    warnings.extend(location_warnings)

    orders = [event.order for event in bible.events]
    event_order_ok = orders == list(range(1, len(orders) + 1))
    if not event_order_ok:
        warnings.append("Event order is not a continuous sequence starting at 1.")

    names = {character.name.strip().casefold() for character in bible.characters}
    names.update(alias.strip().casefold() for character in bible.characters for alias in character.aliases)
    dialogue_warnings = [
        f"Event {event.order} dialogue has unknown speaker '{line.speaker}'."
        for event in bible.events for line in event.dialogue
        if line.speaker and line.speaker.strip().casefold() not in names
    ]
    warnings.extend(dialogue_warnings)

    event_orders = set(orders)
    arc_warnings = [
        f"Story arc '{arc.name}' refers to an unknown event order."
        for arc in bible.story_arcs if any(order not in event_orders for order in arc.event_orders)
    ]
    warnings.extend(arc_warnings)

    checks = {
        "character_references": not any("character" in item.casefold() or "relationship" in item.casefold() for item in warnings),
        "dialogue_speakers": not dialogue_warnings,
        "event_order": event_order_ok,
        "location_references": not location_warnings,
        "story_arc_references": not arc_warnings,
        "world_rules_present": bool(bible.setting or bible.world_rules or bible.locations),
    }
    score = sum(1 for value in checks.values() if value) / max(1, len(checks))
    return {
        "passed": not warnings,
        "score": round(score, 3),
        "decision": "PASS" if not warnings else "FAIL",
        "checks": checks,
        "warnings": warnings,
    }
