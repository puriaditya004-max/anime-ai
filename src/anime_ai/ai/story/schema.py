from pydantic import BaseModel, Field


class Character(BaseModel):
    name: str = Field(description="Character ka naam, bilkul waise jaise story me likha hai")
    aliases: list[str] = Field(description="Nicknames ya doosre naam. Na ho toh khaali list")
    role: str = Field(
        description="protagonist, antagonist, ally, mentor, supporting ya minor"
    )
    description: str = Field(description="Personality aur background, 1-2 sentences")
    appearance: str = Field(
        description="Sirf permanent visual traits jo story me hain: hair, eyes, build, usual kapde, "
        "accessories, scars. Chhota comma-separated phrase. Temporary haalat (geela, ghayal, "
        "thaka hua) nahi. Story me na ho toh khaali string. Kuch invent mat karo"
    )
    abilities: list[str] = Field(description="Powers ya skills. Na ho toh khaali list")
    first_appearance: str = Field(description="Kis chapter ya scene me pehli baar aaya")


class Location(BaseModel):
    name: str
    description: str = Field(description="Jagah kaisi hai, 1-2 sentences")
    atmosphere: str = Field(description="Mood, weather, time of day jo story me ho, warna khaali")


class StoryObject(BaseModel):
    name: str
    description: str
    owner: str = Field(description="Kiske paas hai. Pata na ho toh khaali string")
    significance: str = Field(description="Story me iska kya importance hai")


class Relationship(BaseModel):
    source: str = Field(description="Character ka naam (characters list se match hona chahiye)")
    target: str = Field(description="Doosre character ka naam (characters list se match)")
    type: str = Field(description="friend, enemy, rival, sibling, mentor, family, ally, etc.")
    description: str = Field(description="Ek short line me relationship ka context")


class Event(BaseModel):
    order: int = Field(description="Story ke timeline me kramank, 1 se shuru")
    chapter: str = Field(description="Kis chapter ya scene me hua")
    summary: str = Field(description="Kya hua, 1-2 sentences")
    characters: list[str] = Field(description="Isme shamil characters ke naam")
    location: str = Field(description="Kahan hua. Pata na ho toh khaali string")
    emotion: str = Field(description="Scene ka dominant emotion, jaise fear, anger, hope")


class StoryBible(BaseModel):
    """Story ka structured representation. Aage ka poora pipeline isi par chalega."""

    title: str
    summary: str = Field(description="Poori story ka 3-4 sentence summary")
    genre: str
    setting: str = Field(description="Duniya, samay aur jagah ka overview")
    themes: list[str]
    characters: list[Character]
    locations: list[Location]
    objects: list[StoryObject] = Field(description="Important weapons, items, artifacts")
    relationships: list[Relationship]
    events: list[Event] = Field(description="Major events, timeline ke order me")


class StoryOverview(BaseModel):
    """Lambi story ke alag-alag hisson ka combined overview."""

    summary: str = Field(description="Poori story ka 3-5 sentence summary")
    genre: str
    setting: str = Field(description="Duniya, samay aur jagah ka overview")
    themes: list[str]