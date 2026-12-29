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