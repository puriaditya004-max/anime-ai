import zipfile

import pytest
from docx import Document
from fastapi.testclient import TestClient

from anime_ai.ai.input import FileType, UnsupportedFileError, extract_document
from anime_ai.ai.input.detector import detect_file_type
from anime_ai.main import app


def test_txt_extraction(tmp_path):
    f = tmp_path / "story.txt"
    f.write_text("Ayan aur Ryu dost the.\n\n\n\nKai dushman tha.", encoding="utf-8")
    doc = extract_document(f)
    assert doc.file_type == FileType.TXT
    assert "Ayan" in doc.text
    assert "\n\n\n" not in doc.text


def test_docx_extraction(tmp_path):
    f = tmp_path / "story.docx"
    d = Document()
    d.add_paragraph("Ayan ne Kage-Sword uthayi.")
    d.save(f)
    assert detect_file_type(f) == FileType.DOCX
    doc = extract_document(f)
    assert "Kage-Sword" in doc.text


def test_unknown_type_rejected(tmp_path):
    f = tmp_path / "data.bin"
    f.write_bytes(b"\x00\x01\x02\x03")
    with pytest.raises(UnsupportedFileError):
        extract_document(f)


def test_bad_zip_is_unknown(tmp_path):
    f = tmp_path / "x.zip"
    with zipfile.ZipFile(f, "w") as z:
        z.writestr("hello.txt", "hi")
    assert detect_file_type(f) == FileType.UNKNOWN


def test_upload_endpoint(tmp_path, monkeypatch):
    from anime_ai.core.config import settings

    monkeypatch.setattr(settings, "storage_dir", str(tmp_path))
    client = TestClient(app)
    r = client.post(
        "/api/v1/input/extract",
        files={"file": ("story.txt", "Ayan ne Kai ko haraya.".encode(), "text/plain")},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["file_type"] == "txt"
    assert "Ayan" in body["text_preview"]