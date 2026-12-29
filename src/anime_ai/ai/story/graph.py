from pydantic import BaseModel, Field

from anime_ai.ai.story.schema import StoryBible


class StoryGraphNode(BaseModel):
    node_id: str
    node_type: str
    label: str
    attributes: dict = Field(default_factory=dict)


class StoryGraphEdge(BaseModel):
    source: str
    target: str
    relation: str
    order: int | None = None
    attributes: dict = Field(default_factory=dict)


class StoryGraph(BaseModel):
    nodes: list[StoryGraphNode]
    edges: list[StoryGraphEdge]


def build_story_graph(bible: StoryBible) -> StoryGraph:
    nodes: list[StoryGraphNode] = []
    edges: list[StoryGraphEdge] = []
    canonical: dict[str, str] = {}

    def add(kind: str, label: str, attributes: dict | None = None) -> str:
        key = f"{kind}:{label.strip().casefold()}"
        if key not in canonical:
            canonical[key] = key
            nodes.append(StoryGraphNode(node_id=key, node_type=kind, label=label, attributes=attributes or {}))
        return canonical[key]

    for character in bible.characters:
        add("character", character.name, {"role": character.role, "appearance": character.appearance})
    for location in bible.locations:
        add("location", location.name, {"description": location.description})
    for item in bible.objects:
        add("object", item.name, {"owner": item.owner, "significance": item.significance})
    for character in bible.characters:
        for alias in character.aliases:
            canonical[f"character:{alias.strip().casefold()}"] = f"character:{character.name.strip().casefold()}"

    for rel in bible.relationships:
        edges.append(StoryGraphEdge(
            source=canonical.get(f"character:{rel.source.strip().casefold()}", f"character:{rel.source.strip().casefold()}"),
            target=canonical.get(f"character:{rel.target.strip().casefold()}", f"character:{rel.target.strip().casefold()}"),
            relation=rel.type or "related",
            attributes={"description": rel.description},
        ))
    for item in bible.objects:
        if item.owner:
            edges.append(StoryGraphEdge(
                source=canonical.get(f"character:{item.owner.strip().casefold()}", f"character:{item.owner.strip().casefold()}"),
                target=f"object:{item.name.strip().casefold()}",
                relation="owns",
            ))
    previous_event = None
    for event in sorted(bible.events, key=lambda value: value.order):
        event_id = add("event", f"Event {event.order}", {
            "summary": event.summary, "chapter": event.chapter, "time_marker": event.time_marker,
            "emotion": event.emotion,
        })
        if previous_event:
            edges.append(StoryGraphEdge(source=previous_event, target=event_id, relation="next_event", order=event.order))
        previous_event = event_id
        if event.location:
            loc_id = canonical.get(f"location:{event.location.strip().casefold()}")
            if loc_id:
                edges.append(StoryGraphEdge(source=event_id, target=loc_id, relation="occurs_at", order=event.order))
        for name in event.characters:
            char_id = canonical.get(f"character:{name.strip().casefold()}")
            if char_id:
                edges.append(StoryGraphEdge(source=event_id, target=char_id, relation="features", order=event.order))
    return StoryGraph(nodes=nodes, edges=edges)
