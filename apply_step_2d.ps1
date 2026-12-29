# apply_step_2d.ps1
# Project ke root folder me chalao (jahan src, tests, requirements.txt dikhte hain):
#   powershell -ExecutionPolicy Bypass -File .\apply_step_2d.ps1
# NOTE: .env file ko ye script chhuti nahi (tumhari API key safe rahegi).

$ErrorActionPreference = "Stop"

if (-not (Test-Path "src/anime_ai")) {
    Write-Host "Ye project root nahi hai. 'src' folder wale folder me aao aur dobara chalao." -ForegroundColor Yellow
    exit 1
}

function Write-File($relPath, $content) {
    $full = Join-Path (Get-Location).Path $relPath
    $dir = Split-Path $full -Parent
    New-Item -ItemType Directory -Force -Path $dir | Out-Null
    [System.IO.File]::WriteAllText($full, $content, (New-Object System.Text.UTF8Encoding($false)))
    Write-Host "written: $relPath"
}

Write-File "src/anime_ai/ai/story/schema.py" @'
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
'@

Write-File "src/anime_ai/ai/story/text_utils.py" @'
import re

from anime_ai.ai.story.schema import StoryBible

_NUM = r"(\d+|[ivxlc]+|one|two|three|four|five|six|seven|eight|nine|ten)"
# Sirf asli headings: "Chapter 2", "Episode 5", "Part III", "Prologue". "Part of the village" nahi.
_HEADING = re.compile(
    rf"^\s*((chapter|episode|part|scene|act|book|volume)\s+{_NUM}\b|(prologue|epilogue)\b)",
    re.IGNORECASE,
)
_TERMINAL = (".", "!", "?", ":", '"', "\u201d", "\u2019", "'", ")", "]", "\u2026")


def _should_join(prev: str, line: str) -> bool:
    p = prev.rstrip()
    if _HEADING.match(p) or _HEADING.match(line):
        return False
    if p.endswith(_TERMINAL):
        return False
    if line.lstrip()[:1].islower():
        return True
    return len(p) >= 60


def unwrap_lines(text: str) -> str:
    """PDF/EPUB ki beech-vaakya wali line breaks ko jodta hai.
    Headings aur paragraph ke ant wali lines alag rehti hain."""
    out: list[str] = []
    for line in text.replace("\r\n", "\n").split("\n"):
        if out and line.strip() and out[-1].strip() and _should_join(out[-1], line):
            out[-1] = out[-1].rstrip() + " " + line.lstrip()
        else:
            out.append(line)
    return "\n".join(out)


def _split_long(paragraph: str, max_chars: int) -> list[str]:
    pieces: list[str] = []
    current = ""
    for sentence in re.split(r"(?<=[.!?])\s+", paragraph):
        while len(sentence) > max_chars:  # bahut lambi sentence: hard split
            if current:
                pieces.append(current)
                current = ""
            pieces.append(sentence[:max_chars])
            sentence = sentence[max_chars:]
        if current and len(current) + 1 + len(sentence) > max_chars:
            pieces.append(current)
            current = sentence
        else:
            current = f"{current} {sentence}".strip()
    if current:
        pieces.append(current)
    return pieces


def chunk_text(text: str, max_chars: int) -> list[str]:
    """Text ko paragraph boundaries pe max_chars tak ke hisson me todta hai.

    - Chapter heading aane par, agar chunk aadha bhar chuka hai, toh naya chunk shuru hota hai.
    - Agar koi chapter beech me toot jaye, toh agle chunk ke shuru me
      '[Continuing: <heading>]' line judti hai (is line ki wajah se chunk thoda bada ho sakta hai)."""
    text = text.strip()
    if not text:
        return []
    if len(text) <= max_chars:
        return [text]

    paragraphs: list[str] = []
    for para in re.split(r"\n+", text):
        para = para.strip()
        if not para:
            continue
        if len(para) > max_chars:
            paragraphs.extend(_split_long(para, max_chars))
        else:
            paragraphs.append(para)

    chunks: list[str] = []
    current: list[str] = []
    size = 0
    heading = ""
    for para in paragraphs:
        is_heading = bool(_HEADING.match(para))
        add = len(para) + (1 if current else 0)
        heading_break = is_heading and size >= max_chars * 0.5
        if current and (size + add > max_chars or heading_break):
            chunks.append("\n".join(current))
            current, size = [], 0
            if heading and not is_heading:
                note = f"[Continuing: {heading[:80]}]"
                current.append(note)
                size = len(note)
        add = len(para) + (1 if current else 0)
        current.append(para)
        size += add
        if is_heading:
            heading = para
    if current:
        chunks.append("\n".join(current))
    return chunks


def fix_spacing(s: str) -> str:
    """'shrine,said' -> 'shrine, said' (LLM kabhi space chhod deta hai)."""
    return re.sub(r"([,;:])(?=[A-Za-z])", r"\1 ", s)


def _walk(value):
    if isinstance(value, str):
        return fix_spacing(value)
    if isinstance(value, list):
        return [_walk(v) for v in value]
    if isinstance(value, dict):
        return {k: _walk(v) for k, v in value.items()}
    return value


def normalize_bible_text(bible: StoryBible) -> StoryBible:
    return StoryBible.model_validate(_walk(bible.model_dump()))
'@

Write-File "src/anime_ai/ai/story/merge.py" @'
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
    )
'@

Write-File "src/anime_ai/ai/story/parser.py" @'
from dataclasses import dataclass

from anime_ai.ai.router import LLMAdapter, LLMError, get_llm
from anime_ai.ai.story.merge import merge_bibles
from anime_ai.ai.story.schema import StoryBible, StoryOverview
from anime_ai.ai.story.text_utils import chunk_text, normalize_bible_text, unwrap_lines
from anime_ai.core.config import settings

# Itni badi story ek request me nahi: free-tier quota aur cost ki suraksha ke liye
MAX_TOTAL_CHARS = 400_000


class StoryTooLongError(Exception):
    pass


SYSTEM_PROMPT = """You are a story analyst for an anime production pipeline.
Read the story and extract a structured Story Bible.

Rules:
- Use ONLY information that is in the story. Never invent characters, places, powers or visual details.
- If something is not stated, use an empty string or an empty list.
- Keep names exactly as they appear in the story. The same character must have the SAME name
  in characters, relationships and events.
- Relationships must connect two characters from the characters list.
- Events must be major plot events, in story order, numbered from 1.
- Write descriptions in simple English, even if the story is in another language.
  Keep names and special terms in their original form.
- appearance: only PERMANENT visual traits that anime artists can draw (hair, eyes, build, usual
  clothes, accessories, scars). Write a short comma-separated phrase. Do NOT include temporary
  states such as wet, soaked, injured or tired.
- Copy words exactly. Never join two words together and always put a space after a comma.
- A line like "[Continuing: Chapter 3]" only tells you which chapter this part continues.
  Use that chapter name for events when no new chapter heading appears.
"""

OVERVIEW_SYSTEM_PROMPT = """You combine part-by-part notes of ONE story into a single overview.
Use ONLY the information given. Do not invent anything."""


@dataclass
class ParseResult:
    bible: StoryBible
    chunks: int


def build_prompt(
    text: str,
    title: str | None = None,
    *,
    part: tuple[int, int] | None = None,
    known: str = "",
) -> str:
    header = f"Story title (if known): {title}\n\n" if title else ""
    if part and part[1] > 1:
        header += (
            f"This is part {part[0]} of {part[1]} of the story. "
            "Extract only what happens in THIS part. Events are numbered from 1 inside this part.\n\n"
        )
        if known:
            header += (
                "Known characters from earlier parts. If the same person appears again, "
                "reuse the exact same name (even if the story now calls them by a nickname "
                f"or another name):\n{known}\n\n"
            )
    return f"{header}STORY TEXT:\n{text}"


def _known_characters(partials: list[StoryBible], limit: int = 60) -> str:
    if not partials:
        return ""
    lines = []
    for c in merge_bibles(partials).characters[:limit]:
        line = f"- {c.name}"
        if c.aliases:
            line += f" (also called: {', '.join(c.aliases)})"
        lines.append(line)
    return "\n".join(lines)


def _overview(
    llm: LLMAdapter, partials: list[StoryBible], title: str | None
) -> StoryOverview | None:
    """Saare hisson ke summaries se ek final overview. Fail ho toh None (merge fallback use karega)."""
    merged = merge_bibles(partials)
    notes = "\n".join(f"Part {i}: {b.summary}" for i, b in enumerate(partials, 1))
    names = ", ".join(c.name for c in merged.characters[:30])
    prompt = (
        f"Story title (if known): {title or ''}\n\nPart summaries:\n{notes}\n\n"
        f"Main characters: {names}"
    )
    try:
        return llm.generate_structured(
            prompt, StoryOverview, system=OVERVIEW_SYSTEM_PROMPT, temperature=0.2
        )
    except LLMError:
        return None


def parse_story_with_info(
    text: str,
    *,
    title: str | None = None,
    llm: LLMAdapter | None = None,
    chunk_chars: int | None = None,
) -> ParseResult:
    """Story text -> StoryBible. Lambi story chunks me tootkar parse hoti hai aur merge hoti hai."""
    text = unwrap_lines((text or "").strip()).strip()
    if not text:
        raise ValueError("Story text khaali hai.")
    if len(text) > MAX_TOTAL_CHARS:
        raise StoryTooLongError(
            f"Story {len(text)} characters ki hai, abhi limit {MAX_TOTAL_CHARS} hai."
        )

    llm = llm or get_llm()
    size = chunk_chars or settings.story_chunk_chars
    chunks = chunk_text(text, size)

    partials: list[StoryBible] = []
    for i, chunk in enumerate(chunks, 1):
        prompt = build_prompt(
            chunk,
            title,
            part=(i, len(chunks)),
            known=_known_characters(partials),
        )
        partials.append(
            llm.generate_structured(
                prompt, StoryBible, system=SYSTEM_PROMPT, temperature=0.2
            )
        )

    if len(partials) == 1:
        bible = partials[0]
    else:
        bible = merge_bibles(partials, overview=_overview(llm, partials, title), title=title)

    bible = normalize_bible_text(bible)
    if not bible.title and title:
        bible.title = title
    return ParseResult(bible=bible, chunks=len(chunks))


def parse_story(
    text: str,
    *,
    title: str | None = None,
    llm: LLMAdapter | None = None,
    chunk_chars: int | None = None,
) -> StoryBible:
    return parse_story_with_info(text, title=title, llm=llm, chunk_chars=chunk_chars).bible


def check_bible(bible: StoryBible) -> list[str]:
    """LLM ke output me consistency problems dhundhta hai (galat/ajeeb naam, khaali lists)."""
    warnings: list[str] = []

    if not bible.characters:
        warnings.append("Koi character nahi mila.")

    known: set[str] = set()
    seen: set[str] = set()
    for c in bible.characters:
        key = c.name.strip().lower()
        if key in seen:
            warnings.append(f"Character duplicate hai: '{c.name}'")
        seen.add(key)
        known.add(key)
        known.update(a.strip().lower() for a in c.aliases)

    for r in bible.relationships:
        for who in (r.source, r.target):
            if who.strip().lower() not in known:
                warnings.append(f"Relationship me unknown character: '{who}'")

    for e in bible.events:
        for who in e.characters:
            if who.strip().lower() not in known:
                warnings.append(f"Event {e.order} me unknown character: '{who}'")

    if not bible.events:
        warnings.append("Koi event nahi mila.")

    return warnings
'@

Write-File "tests/test_story.py" @'
import pytest
from ebooklib import epub
from fastapi.testclient import TestClient

from anime_ai.ai.input import extract_document
from anime_ai.ai.router.base import LLMAdapter, LLMError
from anime_ai.ai.story import (
    MAX_TOTAL_CHARS,
    Character,
    Event,
    Location,
    Relationship,
    StoryBible,
    StoryOverview,
    StoryTooLongError,
    check_bible,
    chunk_text,
    fix_spacing,
    merge_bibles,
    parse_story,
    parse_story_with_info,
    unwrap_lines,
)
from anime_ai.main import app


def make_char(name, role="supporting", aliases=None, appearance=""):
    return Character(
        name=name,
        aliases=aliases or [],
        role=role,
        description="desc",
        appearance=appearance,
        abilities=[],
        first_appearance="Chapter 1",
    )


def make_bible():
    return StoryBible(
        title="The Blade of Kage",
        summary="Ayan finds a sword.",
        genre="fantasy",
        setting="Mountain village Ashiro",
        themes=["friendship"],
        characters=[
            make_char("Ayan", "protagonist"),
            make_char("Ryu", "ally"),
            make_char("Kai", "antagonist"),
        ],
        locations=[],
        objects=[],
        relationships=[
            Relationship(source="Ayan", target="Ryu", type="friend", description="best friends"),
            Relationship(source="Ayan", target="Kai", type="enemy", description="duel"),
        ],
        events=[
            Event(
                order=1,
                chapter="Chapter 1",
                summary="Training",
                characters=["Ayan", "Ryu"],
                location="Ashiro",
                emotion="joy",
            )
        ],
    )


class FakeLLM(LLMAdapter):
    """Har StoryBible call pe agla bible deta hai. StoryOverview ke liye alag jawab."""

    name = "fake"
    model = "fake-model"

    def __init__(self, bibles, overview=None, overview_fails=False):
        self.bibles = list(bibles)
        self.overview = overview
        self.overview_fails = overview_fails
        self.prompts = []
        self.system = None
        self.bible_calls = 0
        self.overview_calls = 0

    def generate_text(self, prompt, *, system=None, temperature=0.7):
        return "x"

    def generate_structured(self, prompt, schema, *, system=None, temperature=0.2):
        self.prompts.append(prompt)
        if schema is StoryOverview:
            self.overview_calls += 1
            if self.overview_fails:
                raise LLMError("overview fail")
            return self.overview or StoryOverview(
                summary="Combined summary.", genre="fantasy", setting="Ashiro", themes=["x"]
            )
        self.system = system
        bible = self.bibles[min(self.bible_calls, len(self.bibles) - 1)]
        self.bible_calls += 1
        return bible


# ---------- parser basics ----------
def test_parse_story_sends_text_and_returns_bible():
    llm = FakeLLM([make_bible()])
    bible = parse_story("Ayan aur Ryu dost the.", title="Blade", llm=llm)
    assert bible.characters[0].name == "Ayan"
    assert "Ayan aur Ryu dost the." in llm.prompts[0]
    assert "Blade" in llm.prompts[0]
    assert "Never invent" in llm.system
    assert llm.overview_calls == 0  # single chunk: overview ki zaroorat nahi


def test_empty_story_rejected():
    with pytest.raises(ValueError):
        parse_story("   ", llm=FakeLLM([make_bible()]))


def test_too_long_total_rejected():
    with pytest.raises(StoryTooLongError):
        parse_story("a" * (MAX_TOTAL_CHARS + 1), llm=FakeLLM([make_bible()]))


# ---------- check_bible ----------
def test_check_bible_clean():
    assert check_bible(make_bible()) == []


def test_check_bible_flags_unknown_names_and_duplicates():
    b = make_bible()
    b.relationships.append(
        Relationship(source="Ayan", target="Ghost", type="enemy", description="?")
    )
    b.events[0].characters.append("Nobody")
    b.characters.append(make_char("ayan"))
    warnings = check_bible(b)
    assert any("Ghost" in w for w in warnings)
    assert any("Nobody" in w for w in warnings)
    assert any("duplicate" in w for w in warnings)


def test_check_bible_accepts_aliases():
    b = make_bible()
    b.characters[2] = make_char("Kai", "antagonist", aliases=["The Pale Man"])
    b.relationships.append(
        Relationship(source="Ayan", target="The Pale Man", type="enemy", description="?")
    )
    assert check_bible(b) == []


# ---------- text utils ----------
def test_unwrap_lines_joins_wrapped_sentences_but_keeps_headings():
    text = (
        "The Blade of Kage\n"
        "Chapter 1: The Village\n"
        "Ayan was sixteen years old, a quiet boy with black hair and sharp green eyes. He lived in the\n"
        "mountain village of Ashiro.\n"
        "Ryu was tall and loud."
    )
    out = unwrap_lines(text)
    assert "He lived in the mountain village of Ashiro." in out
    assert out.splitlines()[0] == "The Blade of Kage"
    assert out.splitlines()[1] == "Chapter 1: The Village"
    assert out.splitlines()[-1] == "Ryu was tall and loud."


def test_chunk_text_short_text_single_chunk():
    assert chunk_text("hello world", 100) == ["hello world"]
    assert chunk_text("   ", 100) == []


def test_chunk_text_respects_limit_and_keeps_everything():
    paras = [f"Paragraph {i}. " + ("word " * 30).strip() for i in range(20)]
    text = "\n".join(paras)
    chunks = chunk_text(text, 400)
    assert len(chunks) > 1
    assert all(len(c) <= 400 for c in chunks)
    assert "\n".join(chunks).replace("\n", " ").split() == text.replace("\n", " ").split()


def test_chunk_text_splits_oversized_paragraph():
    text = " ".join(f"Sentence number {i} is here." for i in range(100))
    chunks = chunk_text(text, 300)
    assert len(chunks) > 1
    assert all(len(c) <= 300 for c in chunks)


def test_chunk_text_starts_new_chunk_at_chapter_when_half_full():
    body = "x" * 220
    text = f"{body}\n{body}\nChapter 2\n{body}"
    chunks = chunk_text(text, 500)
    assert any(c.startswith("Chapter 2") for c in chunks)


def test_fix_spacing():
    assert fix_spacing("the shrine,said to cut") == "the shrine, said to cut"
    assert fix_spacing("a;b") == "a; b"
    assert fix_spacing("1,000 and 12:30") == "1,000 and 12:30"


# ---------- merge ----------
def part(chars, rels=None, events=None, **kw):
    return StoryBible(
        title=kw.get("title", ""),
        summary=kw.get("summary", ""),
        genre=kw.get("genre", ""),
        setting=kw.get("setting", ""),
        themes=kw.get("themes", []),
        characters=chars,
        locations=kw.get("locations", []),
        objects=kw.get("objects", []),
        relationships=rels or [],
        events=events or [],
    )


def test_merge_joins_characters_by_alias_and_renumbers_events():
    p1 = part(
        [make_char("Ayan", "minor", appearance="black hair"), make_char("Kai", "antagonist")],
        rels=[Relationship(source="Ayan", target="Kai", type="enemy", description="a")],
        events=[Event(order=1, chapter="C1", summary="s1", characters=["Ayan"], location="", emotion="")],
        summary="Part one.",
        genre="fantasy",
    )
    p2 = part(
        [make_char("the boy", "protagonist", aliases=["Ayan"], appearance="green eyes")],
        rels=[
            Relationship(source="the boy", target="Kai", type="enemy", description="longer description"),
            Relationship(source="Kai", target="Ayan", type="enemy", description="reverse"),
        ],
        events=[
            Event(order=1, chapter="C2", summary="s2", characters=["the boy", "Kai"], location="", emotion=""),
            Event(order=2, chapter="C2", summary="s3", characters=["Kai"], location="", emotion=""),
        ],
        summary="Part two.",
    )
    merged = merge_bibles([p1, p2])

    assert [c.name for c in merged.characters] == ["Ayan", "Kai"]
    ayan = merged.characters[0]
    assert "the boy" in ayan.aliases
    assert ayan.role == "protagonist"  # minor + protagonist -> protagonist
    assert "black hair" in ayan.appearance and "green eyes" in ayan.appearance

    assert len(merged.relationships) == 1  # duplicate + reverse enemy -> ek
    assert merged.relationships[0].description == "longer description"

    assert [e.order for e in merged.events] == [1, 2, 3]
    assert merged.events[1].characters == ["Ayan", "Kai"]  # 'the boy' -> 'Ayan'
    assert merged.summary == "Part one. Part two."  # overview na ho toh fallback
    assert merged.genre == "fantasy"
    assert check_bible(merged) == []


def test_heading_regex_ignores_normal_sentences():
    text = "Part of the village was old and\nquiet."
    assert unwrap_lines(text) == "Part of the village was old and quiet."


def test_chunk_text_adds_continuing_note_when_chapter_splits():
    text = "Chapter 1\n" + "\n".join(("para%d " % i) * 50 for i in range(4))
    chunks = chunk_text(text, 400)
    assert len(chunks) > 1
    assert chunks[0].startswith("Chapter 1")
    assert chunks[1].startswith("[Continuing: Chapter 1]")


def test_merge_locations_by_name_suffix_and_maps_event_locations():
    p1 = part(
        [make_char("Ayan")],
        locations=[Location(name="old shrine", description="short", atmosphere="morning")],
        events=[Event(order=1, chapter="C1", summary="s", characters=["Ayan"], location="old shrine", emotion="")],
    )
    p2 = part(
        [make_char("Ayan")],
        locations=[Location(name="shrine", description="a longer description here", atmosphere="rain")],
        events=[Event(order=1, chapter="C2", summary="s", characters=["Ayan"], location="Shrine", emotion="")],
    )
    merged = merge_bibles([p1, p2])
    assert [l.name for l in merged.locations] == ["old shrine"]
    assert merged.locations[0].description == "a longer description here"
    assert merged.locations[0].atmosphere == "morning, rain"
    assert [e.location for e in merged.events] == ["old shrine", "old shrine"]


def test_merge_different_locations_stay_separate():
    p = part(
        [make_char("Ayan")],
        locations=[Location(name="north tower", description="a", atmosphere=""),
                   Location(name="south tower", description="b", atmosphere="")],
    )
    assert len(merge_bibles([p]).locations) == 2


def test_merge_event_inherits_missing_chapter():
    p1 = part([make_char("Ayan")], events=[
        Event(order=1, chapter="Chapter 3", summary="a", characters=["Ayan"], location="", emotion="")])
    p2 = part([make_char("Ayan")], events=[
        Event(order=1, chapter="", summary="b", characters=["Ayan"], location="", emotion="")])
    merged = merge_bibles([p1, p2])
    assert [e.chapter for e in merged.events] == ["Chapter 3", "Chapter 3"]


def test_merge_appearance_has_no_repeats_or_stray_punctuation():
    p1 = part([make_char("Ryu", appearance="tall, red scarf")])
    p2 = part([make_char("Ryu", appearance="Wears a red scarf.; Wears armor.")])
    p3 = part([make_char("Ryu", appearance="tall")])
    appearance = merge_bibles([p1, p2, p3]).characters[0].appearance
    assert ".;" not in appearance and not appearance.endswith(".")
    assert appearance.lower().count("scarf") == 1
    assert appearance.lower().count("tall") == 1


def test_merge_friend_and_ally_collapse_into_one_relationship():
    p = part(
        [make_char("Ayan"), make_char("Ryu")],
        rels=[
            Relationship(source="Ayan", target="Ryu", type="friend", description="best friends"),
            Relationship(source="Ryu", target="Ayan", type="ally", description="fought together, longer"),
            Relationship(source="Ayan", target="Ryu", type="mentor", description="teaches"),
        ],
    )
    rels = merge_bibles([p]).relationships
    assert len(rels) == 2  # friend/ally ek, mentor alag
    assert {r.type for r in rels} == {"friend", "mentor"}


# ---------- chunked parse ----------
def long_text():
    return "\n".join(f"Chapter {i}\n" + ("Ayan walked through the village. " * 12) for i in range(1, 4))


def test_parse_chunked_calls_llm_per_chunk_plus_overview():
    p1 = part([make_char("Ayan", "protagonist")], title="T")
    p2 = part([make_char("Ryu", "ally", aliases=["the boy in red"])])
    p3 = part([make_char("Ayan", "protagonist")])
    llm = FakeLLM([p1, p2, p3])

    result = parse_story_with_info(long_text(), title="T", llm=llm, chunk_chars=450)

    assert result.chunks >= 2
    assert llm.bible_calls == result.chunks
    assert llm.overview_calls == 1
    assert "Known characters" in llm.prompts[1]
    assert "Ayan" in llm.prompts[1]
    assert result.bible.summary == "Combined summary."
    names = [c.name for c in result.bible.characters]
    assert names.count("Ayan") == 1


def test_parse_chunked_overview_failure_falls_back():
    p = part([make_char("Ayan", "protagonist")], summary="S.", genre="g")
    llm = FakeLLM([p], overview_fails=True)
    result = parse_story_with_info(long_text(), llm=llm, chunk_chars=450)
    assert result.chunks >= 2
    assert result.bible.genre == "g"
    assert "S." in result.bible.summary


def test_parse_fixes_spacing_in_output():
    b = make_bible()
    b.summary = "A sword,said to cut shadows."
    bible = parse_story("short story", llm=FakeLLM([b]))
    assert bible.summary == "A sword, said to cut shadows."


# ---------- API ----------
def _patch_api(monkeypatch, tmp_path, llm):
    from anime_ai.api.v1 import story as story_module
    from anime_ai.core.config import settings

    monkeypatch.setattr(settings, "storage_dir", str(tmp_path))
    monkeypatch.setattr(story_module, "get_llm", lambda: llm)


def test_parse_text_endpoint(tmp_path, monkeypatch):
    _patch_api(monkeypatch, tmp_path, FakeLLM([make_bible()]))
    r = TestClient(app).post(
        "/api/v1/story/parse-text", json={"text": "Ayan ne Kai ko haraya.", "title": "T"}
    )
    assert r.status_code == 200
    body = r.json()
    assert body["story_bible"]["characters"][0]["name"] == "Ayan"
    assert body["warnings"] == []
    assert body["chunks"] == 1
    assert body["saved_to"].endswith(".json")
    assert (tmp_path / "assets" / "story_bibles").exists()


def test_parse_text_endpoint_with_small_chunks(tmp_path, monkeypatch):
    _patch_api(monkeypatch, tmp_path, FakeLLM([make_bible()]))
    r = TestClient(app).post(
        "/api/v1/story/parse-text?chunk_chars=300", json={"text": long_text(), "title": "T"}
    )
    assert r.status_code == 200
    assert r.json()["chunks"] >= 2


def test_parse_file_endpoint(tmp_path, monkeypatch):
    _patch_api(monkeypatch, tmp_path, FakeLLM([make_bible()]))
    r = TestClient(app).post(
        "/api/v1/story/parse",
        files={"file": ("story.txt", "Ayan ne Kai ko haraya.".encode(), "text/plain")},
    )
    assert r.status_code == 200
    assert r.json()["source"]["file_type"] == "txt"


def test_parse_endpoint_empty_text_is_400(tmp_path, monkeypatch):
    _patch_api(monkeypatch, tmp_path, FakeLLM([make_bible()]))
    r = TestClient(app).post("/api/v1/story/parse-text", json={"text": "  "})
    assert r.status_code == 400


def test_parse_endpoint_chunk_chars_too_small_is_422(tmp_path, monkeypatch):
    _patch_api(monkeypatch, tmp_path, FakeLLM([make_bible()]))
    r = TestClient(app).post("/api/v1/story/parse-text?chunk_chars=10", json={"text": "hello"})
    assert r.status_code == 422


# ---------- EPUB ----------
def test_epub_toc_is_not_a_chapter(tmp_path):
    book = epub.EpubBook()
    book.set_identifier("t")
    book.set_title("Test Book")
    book.set_language("en")
    chapters = []
    for i in range(1, 4):
        c = epub.EpubHtml(title=f"Chapter {i}", file_name=f"c{i}.xhtml", lang="en")
        c.content = f"<h2>Chapter {i}</h2><p>Story text number {i}.</p>"
        book.add_item(c)
        chapters.append(c)
    book.toc = tuple(chapters)
    book.add_item(epub.EpubNcx())
    book.add_item(epub.EpubNav())
    book.spine = ["nav"] + chapters
    f = tmp_path / "book.epub"
    epub.write_epub(str(f), book)

    doc = extract_document(f)
    assert doc.metadata["chapter_count"] == 3
    assert len(doc.pages) == 3
    assert doc.pages[0].startswith("Chapter 1")
'@


Write-Host ""
Write-Host "Step 2d files lag gayi. Ab: pytest" -ForegroundColor Green
