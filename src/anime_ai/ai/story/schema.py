from pydantic import BaseModel, Field


class Character(BaseModel):
    name: str
    aliases: list[str] = Field(default_factory=list)
    role: str = ""
    description: str = ""
    appearance: str = ""
    abilities: list[str] = Field(default_factory=list)
    weapons: list[str] = Field(default_factory=list)
    personality: str = ""
    voice_profile: str = ""
    first_appearance: str = ""


class Location(BaseModel):
    name: str
    description: str = ""
    atmosphere: str = ""
    geography: str = ""
    buildings: list[str] = Field(default_factory=list)
    climate: str = ""
    culture: str = ""


class StoryObject(BaseModel):
    name: str
    description: str = ""
    owner: str = ""
    significance: str = ""
    rules: list[str] = Field(default_factory=list)


class Relationship(BaseModel):
    source: str
    target: str
    type: str = ""
    description: str = ""


class DialogueLine(BaseModel):
    speaker: str = ""
    text: str
    emotion: str = ""
    location: str = ""
    event_order: int | None = None


class Conflict(BaseModel):
    name: str
    summary: str
    participants: list[str] = Field(default_factory=list)
    status: str = "active"


class StoryArc(BaseModel):
    name: str
    summary: str
    event_orders: list[int] = Field(default_factory=list)
    characters: list[str] = Field(default_factory=list)


class Event(BaseModel):
    order: int
    chapter: str = ""
    summary: str
    characters: list[str] = Field(default_factory=list)
    location: str = ""
    emotion: str = ""
    time_marker: str = ""
    dialogue: list[DialogueLine] = Field(default_factory=list)


class StoryBible(BaseModel):
    """Structured story, world, and continuity data used by the production pipeline."""

    title: str
    summary: str = ""
    genre: str = ""
    setting: str = ""
    themes: list[str] = Field(default_factory=list)
    characters: list[Character] = Field(default_factory=list)
    locations: list[Location] = Field(default_factory=list)
    objects: list[StoryObject] = Field(default_factory=list)
    relationships: list[Relationship] = Field(default_factory=list)
    events: list[Event] = Field(default_factory=list)
    timeline: list[str] = Field(default_factory=list)
    conflicts: list[Conflict] = Field(default_factory=list)
    story_arcs: list[StoryArc] = Field(default_factory=list)
    world_rules: list[str] = Field(default_factory=list)


class StoryOverview(BaseModel):
    summary: str
    genre: str = ""
    setting: str = ""
    themes: list[str] = Field(default_factory=list)
