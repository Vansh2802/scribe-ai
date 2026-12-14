"""Convert page: reading assignments and previewing every page."""
import io
import zipfile

import pymupdf
import pytest
from fastapi.testclient import TestClient

from app import config
from app.core.assignment import AssignmentError, extract_text, join_pdf_lines
from app.main import app

client = TestClient(app)


@pytest.fixture(scope="module", autouse=True)
def logged_in():
    r = client.post("/api/auth/register", json={"email": "convert@test.dev", "password": "password123"})
    assert r.status_code == 201, r.text
    yield
    client.post("/api/auth/logout")


@pytest.fixture(scope="module")
def style_id(fake_scans) -> str:
    files = [("files", (p.name, p.read_bytes(), "image/png")) for p in fake_scans]
    r = client.post("/api/styles", files=files, data={"name": "convert test"})
    assert r.status_code == 201, r.text
    return r.json()["style_id"]


def _pdf(text: str) -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_textbox(pymupdf.Rect(72, 72, 300, 700), text, fontsize=11)
    data = doc.tobytes()
    doc.close()
    return data


def _docx(paragraphs: list[str]) -> bytes:
    body = "".join(f"<w:p><w:r><w:t>{p}</w:t></w:r></w:p>" for p in paragraphs)
    xml = ('<?xml version="1.0"?><w:document xmlns:w="http://schemas.openxmlformats.org/'
           f'wordprocessingml/2006/main"><w:body>{body}</w:body></w:document>')
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("word/document.xml", xml)
    return buf.getvalue()


def test_pdf_lines_are_joined_into_paragraphs():
    lines = ["Docker is a tool that packages an application with every-",
             "thing it needs so that it runs the same on any machine.",
             "",
             "Stages:",
             "1. Created",
             "2. Running"]
    assert join_pdf_lines(lines).split("\n") == [
        "Docker is a tool that packages an application with everything it needs so that it runs the same on any machine.",
        "", "Stages:", "1. Created", "2. Running"]


def test_pdf_assignment_keeps_paragraphs():
    text, cut = extract_text("a.pdf", _pdf("Q1. What is a container?\nA container packages an app with "
                                           "everything it needs so it runs the same anywhere you start it.\n\n"
                                           "Q2. Why use it?\nSpeed."))
    assert not cut
    assert text.split("\n") == ["Q1. What is a container?",
                                "A container packages an app with everything it needs so it runs the same anywhere you start it.",
                                "", "Q2. Why use it?", "Speed."]


def test_docx_assignment_and_typographic_characters():
    text, _ = extract_text("a.docx", _docx(["Title \u2013 part one", "It\u2019s \u201cdone\u201d\u2026"]))
    assert text == "Title - part one\nIt's \"done\"..."


def test_long_text_is_cut_at_a_word():
    text, cut = extract_text("a.txt", ("word " * 6000).encode())
    assert cut and len(text) <= config.MAX_TEXT_CHARS and text.endswith("word")


@pytest.mark.parametrize("name, data, msg", [
    ("photo.jpg", b"\xff\xd8", "OCR"),
    ("old.doc", b"x", ".docx"),
    ("fake.pdf", b"hello", "isn't a PDF"),
    ("bad.docx", b"not a zip", "Word"),
    ("empty.txt", b"  \n ", "No text"),
])
def test_unreadable_files_say_why(name, data, msg):
    with pytest.raises(AssignmentError, match=msg):
        extract_text(name, data)


def test_extract_endpoint():
    r = client.post("/api/convert/extract", files={"file": ("hw.txt", b"Hello there\nSecond line", "text/plain")})
    assert r.status_code == 200, r.text
    assert r.json() == {"filename": "hw.txt", "text": "Hello there\nSecond line", "chars": 23, "truncated": False}
    r = client.post("/api/convert/extract", files={"file": ("hw.png", b"\x89PNG", "image/png")})
    assert r.status_code == 400 and "OCR" in r.json()["detail"]


def test_preview_every_page(style_id):
    text = "\n".join(["A long assignment needs more than one page of handwriting."] * 60)
    r = client.post("/api/generate/pages", json={"style_id": style_id, "text": text})
    assert r.status_code == 200, r.text
    pages = r.json()["pages"]
    assert len(pages) >= 2 and all(p.startswith("data:image/jpeg;base64,") for p in pages)


def test_convert_needs_login():
    other = TestClient(app)
    assert other.post("/api/convert/extract", files={"file": ("a.txt", b"x", "text/plain")}).status_code == 401


def test_export_photos_as_jpg(style_id):
    r = client.post("/api/generate", json={"style_id": style_id, "text": "Hello there",
                                           "options": {"look": "photo"}, "format": "jpg"})
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg"
    assert r.content[:2] == b"\xff\xd8"
