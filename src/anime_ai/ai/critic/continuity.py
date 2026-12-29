from anime_ai.ai.story.parser import check_bible
from anime_ai.ai.story.schema import StoryBible


def check_continuity(bible: StoryBible) -> dict:
    warnings = check_bible(bible)
    known_locations = {location.name.strip().casefold() for location in bible.locations}
    location_warnings = []
    for event in bible.events:
        if event.location and event.location.strip().casefold() not in known_locations:
            location_warnings.append(
                f"Event {event.order} uses location '{event.location}' absent from locations."
            )
    warnings.extend(location_warnings)

    orders = [event.order for event in bible.events]
    event_order_ok = orders == list(range(1, len(orders) + 1))
    if not event_order_ok:
        warnings.append("Event order is not a continuous sequence starting at 1.")

    character_warnings = [
        warning for warning in warnings
        if "character" in warning.casefold() or "relationship" in warning.casefold()
    ]
    return {
        "passed": not warnings,
        "checks": {
            "character_references": not character_warnings,
            "event_order": event_order_ok,
            "location_references": not location_warnings,
        },
        "warnings": warnings,
    }