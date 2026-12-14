"""Assignment word page: picking subject words, the page itself, reading it back, the API."""
import numpy as np
import pymupdf
import pytest
from fastapi.testclient import TestClient

from app import config
from app.core.assignment import subject_words
from app.core.charset import extra_page, fit_extra_words, get_extra_layout, get_word_layout
from app.core.segment import process_scan, read_page_code
from app.core.template import build_extra_sheet_pdf, render_template_page
from app.main import app


client = TestClient(app)

TEXT = ("Docker is a container platform. A container runs one process. Docker images build containers. "
        "Containers share the kernel. The kernel isolates each container. Docker makes deployment easy. "
        "Deployment with Docker is fast. NASA NASA uses it. Orchestration appears once.")
WORDS_HERE = ["container", "Docker", "containers", "deployment", "kernel"]


# --- picking the words -------------------------------------------------------
def test_subject_words_picks_repeated_long_words():
    words = subject_words(TEXT)
    assert set(words) == set(WORDS_HERE)
    assert words[0] == "container"         # 4 uses x 9 letters: most ink saved
    assert "Orchestration" not in words    # used once
    assert "NASA" not in words             # capitals are built from letters anyway
    assert "the" not in words and "process" not in words  # on the word sheet already
    # one spelling per word; "Deployment" 1 : 1 "deployment" is a tie, so lowercase
    assert len({w.lower() for w in words}) == len(words)


def test_spelling_tie_prefers_lowercase():
    assert subject_words("Kernel panic. The kernel failed.") == ["kernel"]


# --- the page ------------------------------------------------------------------
def test_extra_page_fits_the_page_code_and_page():
    assert extra_page() <= 2 ** len(config.PAGE_CODE_SLOTS_MM) - 2  # page code = page + 1 <= 7
    boxes, labels = get_extra_layout(WORDS_HERE)
    assert {b.page for b in boxes} == {extra_page()} and len(labels) == len(WORDS_HERE)
    for b in boxes:
        assert config.WORD_GRID_LEFT_MM <= b.x_mm and b.x_mm + b.w_mm <= config.WORD_GRID_RIGHT_MM
        assert b.y_mm + b.h_mm < config.MARKER_POSITIONS_MM[2][1]
    assert sum(b.char == "container" for b in boxes) == config.EXTRA_TOP_COPIES


def test_too_many_words_are_cut_to_one_page():
    many = ["virtualisation" + "abcdefghijklmnopqrstuvwxyz"[i % 26] * (1 + i // 26) for i in range(80)]
    kept = fit_extra_words(many)
    assert 5 < len(kept) < len(many) and kept == many[:len(kept)]
    assert {b.page for b in get_extra_layout(kept)[0]} == {extra_page()}


def test_extra_pdf_and_page_code():
    with pymupdf.open(stream=build_extra_sheet_pdf(WORDS_HERE), filetype="pdf") as doc:
        assert len(doc) == 1 and "Docker" in doc[0].get_text()
    img = np.array(render_template_page(extra_page(), extra_words=WORDS_HERE))[:, :, ::-1].copy()
    assert read_page_code(img) == extra_page()


# --- reading it back ---------------------------------------------------------------
@pytest.fixture(scope="module")
def extra_scan(temp_storage):
    from make_fake_scan import make_fake_scans  # scripts/ is on sys.path (conftest)
    return make_fake_scans(temp_storage / "fake_extra_scan", seed=5, extra_words=WORDS_HERE)


def test_every_extra_word_is_read(extra_scan):
    profile = process_scan(extra_scan, "extra", extra_words=WORDS_HERE)
    assert len(profile.words) == len(get_extra_layout(WORDS_HERE)[0])
    assert {w.char for w in profile.words} == set(WORDS_HERE)


def test_extra_page_without_its_list_is_skipped(extra_scan):
    profile = process_scan(extra_scan, "extra")
    assert profile.words == [] and any("assignment word page" in w for w in profile.warnings)


# --- API -------------------------------------------------------------------------
@pytest.fixture(scope="module")
def logged_in():
    r = client.post("/api/auth/register", json={"email": "extra@test.dev", "password": "password123"})
    assert r.status_code == 201, r.text
    yield
    client.post("/api/auth/logout")


def _files(paths):
    return [("files", (p.name, p.read_bytes(), "image/png")) for p in paths]


def test_extra_sheet_flow(logged_in, fake_word_scans, extra_scan):
    r = client.post("/api/styles", files=_files(fake_word_scans), data={"name": "with extra"})
    assert r.status_code == 201, r.text
    sid, sheet_words = r.json()["style_id"], r.json()["word_count"]

    assert client.get(f"/api/styles/{sid}/extra-sheet").status_code == 404  # none made yet
    r = client.post(f"/api/styles/{sid}/extra-sheet", json={"text": "the of and to"})
    assert r.status_code == 400  # nothing worth an extra page

    r = client.post(f"/api/styles/{sid}/extra-sheet", json={"text": TEXT})
    assert r.status_code == 200, r.text
    assert r.json() == {"words": subject_words(TEXT), "left_out": 0}
    pdf = client.get(f"/api/styles/{sid}/extra-sheet")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")

    # The filled page ADDS its words to the word sheet ones.
    r = client.post(f"/api/styles/{sid}/template", files=_files(extra_scan))
    assert r.status_code == 200, r.text
    n_extra = len(get_extra_layout(WORDS_HERE)[0])
    assert r.json()["word_count"] == sheet_words + n_extra

    # Uploading the word sheet again replaces its own words and keeps the extra ones.
    r = client.post(f"/api/styles/{sid}/template", files=_files(fake_word_scans))
    assert r.json()["word_count"] == sheet_words + n_extra
    detail = client.get(f"/api/styles/{sid}").json()
    assert detail["extra_words"] == subject_words(TEXT)
    assert len(get_word_layout()[0]) == sheet_words
