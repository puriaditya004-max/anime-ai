from pydantic import BaseModel

from anime_ai.ai.story.schema import StoryBible


REFERENCE_VIEWS = ("front", "side", "back", "close-up", "full body")
EXPRESSION_POSES = ("happy", "sad", "angry", "fighting", "running", "sitting")


class ReferencePrompt(BaseModel):
    label: str
    prompt: str


class CharacterReferencePack(BaseModel):
    character_id: str
    character_name: str
    aliases: list[str]
    role: str
    description: str
    appearance: str
    abilities: list[str]
    relationships: list[str]
    reference_views: list[ReferencePrompt]
    expression_poses: list[ReferencePrompt]
    continuity_rules: list[str]


def build_reference_pack(bible: StoryBible, character_name: str) -> CharacterReferencePack:
    wanted = (character_name or "").strip().casefold()
    character = next(
        (
            item
            for item in bible.characters
            if wanted == item.name.strip().casefold()
            or wanted in {alias.strip().casefold() for alias in item.aliases}
        ),
        None,
    )
    if character is None:
        raise KeyError(character_name)

    visual = character.appearance.strip() or "No permanent appearance is specified in the story."
    identity = f"{character.name}: {visual}"
    views = [
        ReferencePrompt(
            label=label,
            prompt=(
                f"Create a {label} character reference of {identity}. "
                "Keep the same identity and use only traits stated in the story."
            ),
        )
        for label in REFERENCE_VIEWS
    ]
    poses = [
        ReferencePrompt(
            label=label,
            prompt=(
                f"Show {character.name} in a {label} expression or pose. "
                f"Preserve these known appearance details: {visual} "
                "Do not add unstated clothing, colors, or physical traits."
            ),
        )
        for label in EXPRESSION_POSES
    ]

    names = {character.name.strip().casefold()}
    names.update(alias.strip().casefold() for alias in character.aliases)
    relationships = []
    for relation in bible.relationships:
        if relation.source.strip().casefold() in names:
            relationships.append(f"{relation.type}: {relation.target} — {relation.description}")
        elif relation.target.strip().casefold() in names:
            relationships.append(f"{relation.type}: {relation.source} — {relation.description}")

    rules = [
        "Keep the character identity consistent across all reference views.",
        "Do not invent visual details that are absent from the story.",
    ]
    if character.appearance.strip():
        rules.append(f"Preserve the stated appearance: {character.appearance.strip()}")
    return CharacterReferencePack(
        character_id=character.character_id,
        character_name=character.name,
        aliases=character.aliases,
        role=character.role,
        description=character.description,
        appearance=character.appearance,
        abilities=character.abilities,
        relationships=relationships,
        reference_views=views,
        expression_poses=poses,
        continuity_rules=rules,
    )
