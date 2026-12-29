from pydantic import BaseModel, Field

from anime_ai.ai.story.schema import StoryBible


class WorldRule(BaseModel):
    category: str
    statement: str
    source: str = "story"


class WorldBible(BaseModel):
    title: str
    setting: str
    geography: list[str] = Field(default_factory=list)
    locations: list[dict] = Field(default_factory=list)
    climate_and_weather: list[str] = Field(default_factory=list)
    culture_and_technology: list[str] = Field(default_factory=list)
    magic_or_power_system: list[str] = Field(default_factory=list)
    important_objects: list[dict] = Field(default_factory=list)
    rules: list[WorldRule] = Field(default_factory=list)
    timeline: list[str] = Field(default_factory=list)


def world_from_story(bible: StoryBible) -> WorldBible:
    rules = [WorldRule(category="world", statement=value) for value in bible.world_rules]
    for character in bible.characters:
        for ability in character.abilities:
            rules.append(WorldRule(category="ability", statement=f"{character.name}: {ability}"))
    for item in bible.objects:
        rules.extend(WorldRule(category="object", statement=rule) for rule in item.rules)
    return WorldBible(
        title=bible.title,
        setting=bible.setting,
        geography=[location.geography for location in bible.locations if location.geography],
        locations=[location.model_dump() for location in bible.locations],
        climate_and_weather=[v for v in (location.climate or location.atmosphere for location in bible.locations) if v],
        culture_and_technology=[v for v in (location.culture for location in bible.locations) if v],
        magic_or_power_system=[ability for character in bible.characters for ability in character.abilities],
        important_objects=[item.model_dump() for item in bible.objects],
        rules=rules,
        timeline=bible.timeline or [event.time_marker or event.summary for event in bible.events],
    )


def build_world_bible(bible: StoryBible) -> WorldBible:
    return world_from_story(bible)
