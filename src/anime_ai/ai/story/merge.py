import re

from anime_ai.ai.story.schema import (
    Character,
    Event,
    Location,
    Relationship,
    StoryBible,
    StoryObject,
    StoryOverview,
)

ROLE_RANK = {
    "protagonist": 0,
    "antagonist": 1,
    "mentor": 2,
    "ally": 3,
    "supporting": 4,
    "minor": 5,
}
SYMMETRIC_TYPES = {"friend", "enemy", "rival", "sibling", "ally", "family", "partner"}
# Ek hi pair ke beech friend+ally ya enemy+rival ek hi relationship maane jaate hain
RELATION_FAMILY = {
    "friend": "positive",
    "ally": "positive",
    "partner": "positive",
    "enemy": "negative",
    "rival": "negative",
}


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").strip().lower())


def _longest(values) -> str:
    values = [v for v in values if v]
    return max(values, key=len) if values else ""


def _merge_traits(parts) -> str:
    """Appearance/atmosphere ke tukde jodta hai: repeat aur chhote duplicates hata deta hai."""
    atoms: list[str] = []
    for part in parts:
        for atom in re.split(r"[;,]", part or ""):
            atom = atom.strip().rstrip(".").strip()
            if atom:
                atoms.append(atom)

    unique: list[str] = []
    seen: set[str] = set()
    for atom in atoms:
        key = _norm(atom)
        if key not in seen:
            seen.add(key)
            unique.append(atom)

    keep = [
        a
        for a in unique
        if not any(_norm(a) != _norm(b) and _norm(a) in _norm(b) for b in unique)
    ]
    return ", ".join(keep)


def _dedupe(items) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        key = _norm(item)
        if key and key not in seen:
            seen.add(key)
            out.append(item.strip())
    return out


def _group_characters(partials: list[StoryBible]) -> list[dict]:
    """Jis characters ka koi naam ya alias common ho, unhe ek group me daalta hai."""
    groups: list[dict] = []
    for bible in partials:
        for ch in bible.characters:
            names = {_norm(ch.name)} | {_norm(a) for a in ch.aliases}
            names.discard("")
            hits = [g for g in groups if g["names"] & names]
            if not hits:
                groups.append({"names": set(names), "chars": [ch]})
                continue
            base = hits[0]
            base["names"] |= names
            base["chars"].append(ch)
            for extra in hits[1:]:
                base["names"] |= extra["names"]
                base["chars"].extend(extra["chars"])
                groups.remove(extra)
    return groups


def _build_characters(groups: list[dict]) -> tuple[list[Character], dict[str, str]]:
    merged: list[Character] = []
    alias_map: dict[str, str] = {}
    for g in groups:
        chars: list[Character] = g["chars"]
        canonical = chars[0].name.strip()
        all_names: list[str] = []
        for c in chars:
            all_names.append(c.name)
            all_names.extend(c.aliases)
        merged.append(
            Character(
                name=canonical,
                aliases=[n for n in _dedupe(all_names) if _norm(n) != _norm(canonical)],
                role=min((c.role for c in chars), key=lambda r: ROLE_RANK.get(_norm(r), 6)),
                description=_longest(c.description for c in chars),
                appearance=_merge_traits(c.appearance for c in chars),
                abilities=_dedupe(a for c in chars for a in c.abilities),
                first_appearance=next((c.first_appearance for c in chars if c.first_appearance), ""),
            )
        )
        for n in g["names"]:
            alias_map[n] = canonical
    return merged, alias_map


def _loc_key(name: str) -> str:
    n = _norm(name)
    return n[4:] if n.startswith("the ") else n


def _loc_match(a: str, b: str) -> bool:
    """'old shrine' aur 'shrine' ek hi jagah maani jaati hain (naam ka ant same ho toh)."""
    return a == b or a.endswith(" " + b) or b.endswith(" " + a)


def _build_locations(partials: list[StoryBible]) -> tuple[list[Location], dict[str, str]]:
    groups: list[dict] = []
    for bible in partials:
        for loc in bible.locations:
            key = _loc_key(loc.name)
            if not key:
                continue
            hits = [g for g in groups if any(_loc_match(key, k) for k in g["keys"])]
            if not hits:
                groups.append({"keys": {key}, "locs": [loc]})
                continue
            base = hits[0]
            base["keys"].add(key)
            base["locs"].append(loc)
            for extra in hits[1:]:
                base["keys"] |= extra["keys"]
                base["locs"].extend(extra["locs"])
                groups.remove(extra)

    merged: list[Location] = []
    loc_map: dict[str, str] = {}
    for g in groups:
        locs: list[Location] = g["locs"]
        canonical = max(locs, key=lambda l: len(_loc_key(l.name))).name.strip()
        merged.append(
            Location(
                name=canonical,
                description=_longest(l.description for l in locs),
                atmosphere=_merge_traits(l.atmosphere for l in locs),
            )
        )
        for l in locs:
            loc_map[_norm(l.name)] = canonical
            loc_map[_loc_key(l.name)] = canonical
    return merged, loc_map


def _relation_key(src: str, tgt: str, rtype: str) -> tuple:
    if rtype in SYMMETRIC_TYPES:
        family = RELATION_FAMILY.get(rtype, rtype)
        return (frozenset({_norm(src), _norm(tgt)}), family)
    return (_norm(src), _norm(tgt), rtype)


def merge_bibles(
    partials: list[StoryBible],
    overview: StoryOverview | None = None,
    title: str | None = None,
) -> StoryBible:
    """Alag-alag hisson ke StoryBibles ko ek me jodta hai: characters aur locations merge,
    duplicates hatao, events ko dobara 1..N number do."""
    characters, alias_map = _build_characters(_group_characters(partials))
    locations, loc_map = _build_locations(partials)

    def canon(name: str) -> str:
        return alias_map.get(_norm(name), name.strip())

    def canon_loc(name: str) -> str:
        if not name:
            return ""
        return loc_map.get(_norm(name)) or loc_map.get(_loc_key(name)) or name.strip()

    # objects
    objects: dict[str, StoryObject] = {}
    for b in partials:
        for obj in b.objects:
            key = _norm(obj.name)
            if not key:
                continue
            owner = canon(obj.owner) if obj.owner else ""
            if key not in objects:
                objects[key] = obj.model_copy(update={"owner": owner})
            else:
                old = objects[key]
                old.description = _longest([old.description, obj.description])
                old.significance = _longest([old.significance, obj.significance])
                old.owner = owner or old.owner

    # relationships
    relationships: dict[tuple, Relationship] = {}
    for b in partials:
        for rel in b.relationships:
            src, tgt = canon(rel.source), canon(rel.target)
            if _norm(src) == _norm(tgt):
                continue
            key = _relation_key(src, tgt, _norm(rel.type))
            if key not in relationships:
                relationships[key] = rel.model_copy(update={"source": src, "target": tgt})
            else:
                old = relationships[key]
                old.description = _longest([old.description, rel.description])

    # events (chapter khaali ho toh pichle event ka chapter le lo)
    events: list[Event] = []
    last_chapter = ""
    for b in partials:
        for ev in sorted(b.events, key=lambda e: e.order):
            chapter = ev.chapter or last_chapter
            if ev.chapter:
                last_chapter = ev.chapter
            events.append(
                ev.model_copy(
                    update={
                        "order": len(events) + 1,
                        "chapter": chapter,
                        "location": canon_loc(ev.location),
                        "characters": _dedupe(canon(c) for c in ev.characters),
                    }
                )
            )

    # overview
    if overview is not None:
        summary, genre, setting, themes = (
            overview.summary,
            overview.genre,
            overview.setting,
            list(overview.themes),
        )
    else:
        summary = " ".join(b.summary.strip() for b in partials if b.summary.strip())
        genre = next((b.genre for b in partials if b.genre), "")
        setting = next((b.setting for b in partials if b.setting), "")
        themes = _dedupe(t for b in partials for t in b.themes)

    conflicts: dict[str, object] = {}
    arcs: dict[str, object] = {}
    for bible in partials:
        for conflict in bible.conflicts:
            key = _norm(conflict.name)
            if key and key not in conflicts:
                conflicts[key] = conflict.model_copy(update={"participants": _dedupe(canon(name) for name in conflict.participants)})
        for arc in bible.story_arcs:
            key = _norm(arc.name)
            if not key:
                continue
            if key not in arcs:
                arcs[key] = arc.model_copy(update={"characters": _dedupe(canon(name) for name in arc.characters)})
            else:
                old_arc = arcs[key]
                old_arc.event_orders = list(dict.fromkeys(old_arc.event_orders + arc.event_orders))
                old_arc.characters = _dedupe(old_arc.characters + [canon(name) for name in arc.characters])
    timeline = _dedupe(item for bible in partials for item in bible.timeline)
    if not timeline:
        timeline = [event.time_marker for event in events if event.time_marker]
    world_rules = _dedupe(item for bible in partials for item in bible.world_rules)

    return StoryBible(
        title=next((b.title for b in partials if b.title), title or ""),
        summary=summary,
        genre=genre,
        setting=setting,
        themes=themes,
        characters=characters,
        locations=locations,
        objects=list(objects.values()),
        relationships=list(relationships.values()),
        events=events,
        timeline=timeline,
        conflicts=list(conflicts.values()),
        story_arcs=list(arcs.values()),
        world_rules=world_rules,
    )
