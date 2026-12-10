"""End-to-end API tests with FastAPI's TestClient."""
import io
import zipfile

import pytest
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


@pytest.fixture(scope="module")
def api_style_id(fake_scans) -> str:
    files = [("files", (p.name, p.read_bytes(), "image/png")) for p in fake_scans]
    r = client.post("/api/styles", files=files, data={"name": "api test"})
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["glyph_count"] == 231 and body["missing_chars"] == []
    return body["style_id"]


def test_health():
    assert client.get("/api/health").json() == {"status": "ok"}


def test_template_download():
    r = client.get("/api/template")
    assert r.status_code == 200
    assert r.headers["content-type"] == "application/pdf"
    assert r.content.startswith(b"%PDF")


def test_list_and_get_style(api_style_id):
    assert any(s["style_id"] == api_style_id for s in client.get("/api/styles").json())
    detail = client.get(f"/api/styles/{api_style_id}").json()
    assert detail["name"] == "api test" and len(detail["glyphs"]) == 231
    glyph = detail["glyphs"][0]["file"]
    r = client.get(f"/api/styles/{api_style_id}/glyphs/{glyph}")
    assert r.status_code == 200 and r.headers["content-type"] == "image/png"
    assert client.get(f"/api/styles/{api_style_id}/glyphs/nope.png").status_code == 404


def test_generate_png(api_style_id):
    r = client.post("/api/generate", json={"style_id": api_style_id, "text": "Hello world!",
                                           "options": {"seed": 1}, "format": "png"})
    assert r.status_code == 200 and r.headers["content-type"] == "image/png"
    assert r.content[:8] == b"\x89PNG\r\n\x1a\n"


def test_generate_multipage_png_is_zip(api_style_id):
    text = "\n\n".join(["many words here " * 10] * 15)
    r = client.post("/api/generate", json={"style_id": api_style_id, "text": text})
    assert r.headers["content-type"] == "application/zip"
    assert len(zipfile.ZipFile(io.BytesIO(r.content)).namelist()) >= 2


def test_generate_pdf(api_style_id):
    r = client.post("/api/generate", json={"style_id": api_style_id, "text": "PDF test", "format": "pdf"})
    assert r.status_code == 200 and r.content.startswith(b"%PDF")


def test_preview(api_style_id):
    r = client.post("/api/generate/preview", json={"style_id": api_style_id, "text": "preview"})
    assert r.status_code == 200 and r.headers["content-type"] == "image/png"


def test_unknown_style_404():
    r = client.post("/api/generate", json={"style_id": "doesnotexist", "text": "x"})
    assert r.status_code == 404
    assert client.get("/api/styles/deadbeef").status_code == 404


def test_validation_errors(api_style_id):
    assert client.post("/api/generate", json={"style_id": api_style_id, "text": "x" * 5001}).status_code == 422
    r = client.post("/api/generate", json={"style_id": api_style_id, "text": "x",
                                           "options": {"ink_color": "blue"}})
    assert r.status_code == 422


def test_bad_uploads():
    r = client.post("/api/styles", files=[("files", ("a.txt", b"hello", "text/plain"))], data={"name": "x"})
    assert r.status_code == 400 and "JPG or PNG" in r.json()["detail"]
    r = client.post("/api/styles", files=[("files", ("a.png", b"notanimage", "image/png"))], data={"name": "x"})
    assert r.status_code == 400 and "decode" in r.json()["detail"]
    blank = io.BytesIO()
    from PIL import Image
    Image.new("RGB", (800, 1000), "white").save(blank, "PNG")
    r = client.post("/api/styles", files=[("files", ("b.png", blank.getvalue(), "image/png"))], data={"name": "x"})
    assert r.status_code == 400 and "corner squares" in r.json()["detail"]


def test_delete_style(api_style_id):
    assert client.delete(f"/api/styles/{api_style_id}").status_code == 204
    assert client.get(f"/api/styles/{api_style_id}").status_code == 404
