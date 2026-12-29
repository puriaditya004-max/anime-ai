# apply_step_2b.ps1
# Project ke root folder me chalao (jahan src, tests, requirements.txt dikhte hain):
#   powershell -ExecutionPolicy Bypass -File .\apply_step_2b.ps1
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

Write-File "src/anime_ai/core/config.py" @'
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "Anime AI"
    database_url: str = "postgresql+psycopg://anime:anime@localhost:5432/anime_ai"
    redis_url: str = "redis://localhost:6379/0"
    storage_dir: str = "storage"

    # LLM (Model Router)
    llm_provider: str = "gemini"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-4-hydrogen"

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()
'@

Write-File ".env.example" @'
APP_NAME=Anime AI
DATABASE_URL=postgresql+psycopg://anime:anime@localhost:5432/anime_ai
REDIS_URL=redis://localhost:6379/0
STORAGE_DIR=storage
LLM_PROVIDER=gemini
GEMINI_API_KEY=
GEMINI_MODEL=gemini-4-hydrogen
'@

Write-File "src/anime_ai/ai/input/extractors.py" @'
import re
from html.parser import HTMLParser
from pathlib import Path

from anime_ai.ai.input.models import ExtractedDocument, FileType


def _clean(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


# ---------- TXT ----------
def extract_txt(path: Path, filename: str) -> ExtractedDocument:
    raw = path.read_bytes()
    text = None
    for enc in ("utf-8-sig", "utf-16", "cp1252"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeError:
            continue
    warnings = []
    if text is None:
        text = raw.decode("utf-8", errors="replace")
        warnings.append("Encoding detect nahi hui, kuch characters kharab ho sakte hain.")
    return ExtractedDocument(
        filename=filename,
        file_type=FileType.TXT,
        text=_clean(text),
        warnings=warnings,
    )


# ---------- PDF ----------
def extract_pdf(path: Path, filename: str) -> ExtractedDocument:
    from pypdf import PdfReader

    reader = PdfReader(str(path))
    if reader.is_encrypted:
        if reader.decrypt("") == 0:
            raise ValueError("PDF password-protected hai.")

    pages = [_clean(page.extract_text() or "") for page in reader.pages]
    text = _clean("\n\n".join(pages))

    warnings = []
    if len(text) < 20:
        warnings.append(
            "PDF me text nahi mila. Ye scanned/image PDF lagti hai, OCR chahiye (baad ke step me)."
        )

    metadata = {"page_count": len(pages)}
    if reader.metadata and reader.metadata.title:
        metadata["title"] = str(reader.metadata.title)

    return ExtractedDocument(
        filename=filename,
        file_type=FileType.PDF,
        text=text,
        pages=pages,
        metadata=metadata,
        warnings=warnings,
    )


# ---------- DOCX ----------
def extract_docx(path: Path, filename: str) -> ExtractedDocument:
    from docx import Document

    doc = Document(str(path))
    parts = [p.text for p in doc.paragraphs]

    for table in doc.tables:
        for row in table.rows:
            cells = [c.text.strip() for c in row.cells if c.text.strip()]
            if cells:
                parts.append(" | ".join(cells))

    title = doc.core_properties.title
    return ExtractedDocument(
        filename=filename,
        file_type=FileType.DOCX,
        text=_clean("\n".join(parts)),
        metadata={"title": title} if title else {},
    )


# ---------- EPUB ----------
class _HTMLToText(HTMLParser):
    BLOCK_TAGS = {"p", "div", "br", "li", "h1", "h2", "h3", "h4", "h5", "h6", "tr"}

    def __init__(self):
        super().__init__()
        self.parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self._skip += 1
        elif tag in self.BLOCK_TAGS:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self._skip = max(0, self._skip - 1)
        elif tag in self.BLOCK_TAGS:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self._skip:
            self.parts.append(data)


def _html_to_text(html: bytes) -> str:
    parser = _HTMLToText()
    parser.feed(html.decode("utf-8", errors="replace"))
    return _clean("".join(parser.parts))


def extract_epub(path: Path, filename: str) -> ExtractedDocument:
    import ebooklib
    from ebooklib import epub

    book = epub.read_epub(str(path), options={"ignore_ncx": True})

    chapters = []
    for item_id, _linear in book.spine:
        item = book.get_item_with_id(item_id)
        if item is None:
            continue
        # Sirf asli chapters lo: table of contents (nav) aur non-document items skip
        if item.get_type() != ebooklib.ITEM_DOCUMENT:
            continue
        if isinstance(item, epub.EpubNav) or "nav" in (getattr(item, "properties", None) or []):
            continue
        text = _html_to_text(item.get_content())
        if text:
            chapters.append(text)

    metadata = {"chapter_count": len(chapters)}
    titles = book.get_metadata("DC", "title")
    if titles:
        metadata["title"] = titles[0][0]

    return ExtractedDocument(
        filename=filename,
        file_type=FileType.EPUB,
        text=_clean("\n\n".join(chapters)),
        pages=chapters,
        metadata=metadata,
    )
'@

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
        description="Sirf wahi visual details jo story me hain: hair, eyes, kapde, accessories, "
        "body. Story me na ho toh khaali string. Kuch invent mat karo"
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
'@

Write-File "src/anime_ai/ai/story/parser.py" @'
from anime_ai.ai.router import LLMAdapter, get_llm
from anime_ai.ai.story.schema import StoryBible

# Abhi single-pass parser hai. Isse lambi story ke liye chunking Step 2c me aayegi.
MAX_STORY_CHARS = 80_000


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
- appearance: only visual details that anime artists can draw (hair, eyes, clothes, accessories, build).
"""


def build_prompt(text: str, title: str | None = None) -> str:
    header = f"Story title (if known): {title}\n\n" if title else ""
    return f"{header}STORY TEXT:\n{text}"


def parse_story(
    text: str, *, title: str | None = None, llm: LLMAdapter | None = None
) -> StoryBible:
    """Story text -> StoryBible (LLM se structured output)."""
    text = (text or "").strip()
    if not text:
        raise ValueError("Story text khaali hai.")
    if len(text) > MAX_STORY_CHARS:
        raise StoryTooLongError(
            f"Story {len(text)} characters ki hai, abhi limit {MAX_STORY_CHARS} hai. "
            "Lambi story ke liye chunking agle step me aayegi."
        )

    llm = llm or get_llm()
    return llm.generate_structured(
        build_prompt(text, title),
        StoryBible,
        system=SYSTEM_PROMPT,
        temperature=0.2,
    )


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

Write-File "src/anime_ai/ai/story/__init__.py" @'
from anime_ai.ai.story.parser import (
    MAX_STORY_CHARS,
    StoryTooLongError,
    check_bible,
    parse_story,
)
from anime_ai.ai.story.schema import (
    Character,
    Event,
    Location,
    Relationship,
    StoryBible,
    StoryObject,
)

__all__ = [
    "MAX_STORY_CHARS",
    "Character",
    "Event",
    "Location",
    "Relationship",
    "StoryBible",
    "StoryObject",
    "StoryTooLongError",
    "check_bible",
    "parse_story",
]
'@

Write-File "src/anime_ai/api/v1/story.py" @'
import json
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, File, HTTPException, UploadFile
from pydantic import BaseModel

from anime_ai.ai.input import UnsupportedFileError, extract_document
from anime_ai.ai.router import LLMError, get_llm
from anime_ai.ai.story import StoryTooLongError, StoryBible, check_bible, parse_story
from anime_ai.core.config import settings

router = APIRouter(prefix="/story", tags=["story"])

MAX_UPLOAD_BYTES = 50 * 1024 * 1024  # 50 MB


class ParseTextRequest(BaseModel):
    text: str
    title: str | None = None


def _save_bible(bible: StoryBible) -> str:
    folder = Path(settings.storage_dir) / "assets" / "story_bibles"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{uuid4().hex}.json"
    path.write_text(
        json.dumps(bible.model_dump(), ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return str(path)


def _parse(text: str, title: str | None, source: dict, extra_warnings: list[str]):
    try:
        bible = parse_story(text, title=title, llm=get_llm())
    except StoryTooLongError as e:
        raise HTTPException(status_code=413, detail=str(e))
    except LLMError as e:
        raise HTTPException(status_code=502, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    return {
        "source": source,
        "warnings": extra_warnings + check_bible(bible),
        "saved_to": _save_bible(bible),
        "story_bible": bible.model_dump(),
    }


@router.post("/parse-text")
def parse_text(body: ParseTextRequest):
    """Seedha text se Story Bible banao (quick test ke liye)."""
    source = {"type": "text", "word_count": len(body.text.split())}
    return _parse(body.text, body.title, source, [])


@router.post("/parse")
def parse_file(file: UploadFile = File(...)):
    """File upload (TXT/PDF/DOCX/EPUB) -> text extract -> Story Bible."""
    original_name = Path(file.filename or "upload").name
    content = file.file.read()

    if not content:
        raise HTTPException(status_code=400, detail="File khaali hai.")
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="File 50 MB se badi hai.")

    uploads = Path(settings.storage_dir) / "uploads"
    uploads.mkdir(parents=True, exist_ok=True)
    dest = uploads / f"{uuid4().hex}_{original_name}"
    dest.write_bytes(content)

    try:
        doc = extract_document(dest, filename=original_name)
    except UnsupportedFileError as e:
        raise HTTPException(status_code=415, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=422, detail=f"File read nahi ho payi: {e}")

    title = doc.metadata.get("title") or Path(original_name).stem
    source = {
        "type": "file",
        "filename": doc.filename,
        "file_type": doc.file_type.value,
        "word_count": doc.word_count,
        "page_count": len(doc.pages),
    }
    return _parse(doc.text, title, source, list(doc.warnings))
'@

Write-File "src/anime_ai/api/v1/router.py" @'
from fastapi import APIRouter

from anime_ai.api.v1 import input as input_routes
from anime_ai.api.v1 import llm as llm_routes
from anime_ai.api.v1 import story as story_routes

api_router = APIRouter()
api_router.include_router(input_routes.router)
api_router.include_router(llm_routes.router)
api_router.include_router(story_routes.router)
'@

Write-File "tests/test_story.py" @'
import pytest
from ebooklib import epub
from fastapi.testclient import TestClient

from anime_ai.ai.input import extract_document
from anime_ai.ai.router.base import LLMAdapter
from anime_ai.ai.story import (
    MAX_STORY_CHARS,
    Character,
    Event,
    Relationship,
    StoryBible,
    StoryTooLongError,
    check_bible,
    parse_story,
)
from anime_ai.main import app


def make_char(name, role="supporting", aliases=None):
    return Character(
        name=name,
        aliases=aliases or [],
        role=role,
        description="desc",
        appearance="",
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
    name = "fake"
    model = "fake-model"

    def __init__(self, bible):
        self.bible = bible
        self.prompt = None
        self.system = None

    def generate_text(self, prompt, *, system=None, temperature=0.7):
        return "x"

    def generate_structured(self, prompt, schema, *, system=None, temperature=0.2):
        self.prompt = prompt
        self.system = system
        assert schema is StoryBible
        return self.bible


def test_parse_story_sends_text_and_returns_bible():
    llm = FakeLLM(make_bible())
    bible = parse_story("Ayan aur Ryu dost the.", title="Blade", llm=llm)
    assert bible.characters[0].name == "Ayan"
    assert "Ayan aur Ryu dost the." in llm.prompt
    assert "Blade" in llm.prompt
    assert "Never invent" in llm.system


def test_empty_story_rejected():
    with pytest.raises(ValueError):
        parse_story("   ", llm=FakeLLM(make_bible()))


def test_too_long_story_rejected():
    with pytest.raises(StoryTooLongError):
        parse_story("a" * (MAX_STORY_CHARS + 1), llm=FakeLLM(make_bible()))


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


def test_parse_text_endpoint(tmp_path, monkeypatch):
    from anime_ai.api.v1 import story as story_module
    from anime_ai.core.config import settings

    monkeypatch.setattr(settings, "storage_dir", str(tmp_path))
    monkeypatch.setattr(story_module, "get_llm", lambda: FakeLLM(make_bible()))

    r = TestClient(app).post(
        "/api/v1/story/parse-text", json={"text": "Ayan ne Kai ko haraya.", "title": "T"}
    )
    assert r.status_code == 200
    body = r.json()
    assert body["story_bible"]["characters"][0]["name"] == "Ayan"
    assert body["warnings"] == []
    assert body["saved_to"].endswith(".json")
    assert (tmp_path / "assets" / "story_bibles").exists()


def test_parse_file_endpoint(tmp_path, monkeypatch):
    from anime_ai.api.v1 import story as story_module
    from anime_ai.core.config import settings

    monkeypatch.setattr(settings, "storage_dir", str(tmp_path))
    monkeypatch.setattr(story_module, "get_llm", lambda: FakeLLM(make_bible()))

    r = TestClient(app).post(
        "/api/v1/story/parse",
        files={"file": ("story.txt", "Ayan ne Kai ko haraya.".encode(), "text/plain")},
    )
    assert r.status_code == 200
    assert r.json()["source"]["file_type"] == "txt"


def test_parse_endpoint_empty_text_is_400(tmp_path, monkeypatch):
    from anime_ai.api.v1 import story as story_module
    from anime_ai.core.config import settings

    monkeypatch.setattr(settings, "storage_dir", str(tmp_path))
    monkeypatch.setattr(story_module, "get_llm", lambda: FakeLLM(make_bible()))
    r = TestClient(app).post("/api/v1/story/parse-text", json={"text": "  "})
    assert r.status_code == 400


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
Write-Host "Step 2b files lag gayi. Ab: pytest" -ForegroundColor Green
