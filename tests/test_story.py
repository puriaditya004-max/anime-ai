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