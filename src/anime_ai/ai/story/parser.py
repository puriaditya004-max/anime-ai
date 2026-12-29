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
  Use that chapter name for events when no new chapter heading appears.\n- Extract important dialogue, story arcs, conflicts, timeline markers, and world rules when present.\n- Keep dialogue verbatim and attach it to the event where it occurs.\n- Do not invent an arc, conflict, power, location, or rule that the source does not establish.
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
    """Validate references and ordering in a structured Story Bible."""
    warnings: list[str] = []
    if not bible.characters:
        warnings.append("No characters were found.")
    if not bible.events:
        warnings.append("No story events were found.")

    known: set[str] = set()
    seen: set[str] = set()
    for character in bible.characters:
        key = character.name.strip().casefold()
        if not key:
            warnings.append("A character has an empty name.")
        if key in seen:
            warnings.append(f"duplicate character: '{character.name}'")
        seen.add(key)
        known.add(key)
        known.update(alias.strip().casefold() for alias in character.aliases)

    for relationship in bible.relationships:
        for name in (relationship.source, relationship.target):
            if name.strip().casefold() not in known:
                warnings.append(f"Relationship references unknown character: '{name}'")
        if relationship.source.strip().casefold() == relationship.target.strip().casefold():
            warnings.append(f"Relationship for '{relationship.source}' points to itself.")

    for event in bible.events:
        for name in event.characters:
            if name.strip().casefold() not in known:
                warnings.append(f"Event {event.order} references unknown character: '{name}'")
        for line in event.dialogue:
            if line.speaker and line.speaker.strip().casefold() not in known:
                warnings.append(f"Event {event.order} dialogue references unknown speaker: '{line.speaker}'")

    for item in bible.objects:
        if item.owner and item.owner.strip().casefold() not in known:
            warnings.append(f"Object '{item.name}' has unknown owner '{item.owner}'.")

    orders = [event.order for event in bible.events]
    if len(orders) != len(set(orders)):
        warnings.append("Event order contains duplicates.")
    if orders != sorted(orders):
        warnings.append("Events are not in chronological order.")
    return warnings
