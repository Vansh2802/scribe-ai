"""Word sheet: layout, printable PDF, reading filled sheets, and rendering whole words."""
import random

import pymupdf
import numpy as np
import pytest
from fastapi.testclient import TestClient

from app import config
from app.core.charset import WORDS, get_word_layout, num_pages, num_word_pages
from app.core.render import _bank_word, render_text
from app.core.segment import process_scan, read_page_code
from app.core.style_store import Glyph, StyleProfile, load_style, save_style
from app.core.template import build_word_sheet_pdf, render_template_page
from app.main import app
from app.models.schemas import RenderOptions

client = TestClient(app)


# --- layout + PDF ----------------------------------------------------------
def test_word_layout_fits_the_page_and_page_codes():
    boxes, labels = get_word_layout()
    assert len(WORDS) == len(set(WORDS)) == len(labels)
    # page-code squares are 3 bits: letter pages + word pages must fit in 1..7
    assert num_pages() + num_word_pages() <= 2 ** len(config.PAGE_CODE_SLOTS_MM) - 1
    w, h = config.PAGE_SIZES_MM["A4"]
    for b in boxes:
        assert num_pages() <= b.page < num_pages() + num_word_pages()
        assert config.WORD_GRID_LEFT_MM <= b.x_mm and b.x_mm + b.w_mm <= config.WORD_GRID_RIGHT_MM
        assert b.y_mm > config.MARKER_POSITIONS_MM[0][1] + config.MARKER_SIZE_MM
        assert b.y_mm + b.h_mm < config.MARKER_POSITIONS_MM[2][1]
    for i, a in enumerate(boxes):  # no two boxes overlap
        for b in boxes[i + 1:]:
            if a.page == b.page:
                assert (a.x_mm + a.w_mm <= b.x_mm or b.x_mm + b.w_mm <= a.x_mm
                        or a.y_mm + a.h_mm <= b.y_mm or b.y_mm + b.h_mm <= a.y_mm)
    top = [b for b in boxes if b.char == "the"]
    assert len(top) == config.WORD_TOP_COPIES


def test_word_sheet_pdf(tmp_path):
    path = build_word_sheet_pdf(tmp_path / "w.pdf")
    with pymupdf.open(path) as doc:
        assert len(doc) == num_word_pages()
        assert any("because" in p.get_text() for p in doc)


def test_word_page_code_is_read_back():
    page = num_pages()  # first word page
    img = np.array(render_template_page(page))[:, :, ::-1].copy()  # RGB -> BGR
    assert read_page_code(img) == page


# --- reading a filled word sheet --------------------------------------------
@pytest.fixture(scope="module")
def word_profile(fake_word_scans) -> StyleProfile:
    return process_scan(fake_word_scans, "words")


def test_every_word_is_read(word_profile):
    assert word_profile.glyphs == []  # a word sheet alone gives no letters
    assert len(word_profile.words) == len(get_word_layout()[0])
    assert {w.char for w in word_profile.words} == set(WORDS)


def test_words_are_scaled_to_one_x_height(word_profile):
    from app.core.learn import core_band
    bands = [core_band((np.asarray(w.image)[..., 3] > 128).astype(np.uint8))[0] for w in word_profile.words]
    assert abs(np.median(bands) - config.WORD_BANK_X_HEIGHT) <= 2


def test_words_save_and_load(word_profile, style):
    both = StyleProfile(name="both", glyphs=style.glyphs, words=word_profile.words)
    saved = save_style(both)
    back = load_style(saved.style_id)
    assert len(back.words) == len(word_profile.words) and len(back.glyphs) == len(style.glyphs)
    the = back.word_bank()["the"]  # "the" and "The" share one key, each written WORD_TOP_COPIES times
    assert sorted({w.char for w in the}) == ["The", "the"] and len(the) == 2 * config.WORD_TOP_COPIES


# --- rendering ---------------------------------------------------------------
def _glyph(word: str) -> Glyph:
    from PIL import Image
    return Glyph(word, 0, Image.new("RGBA", (10, 10)), 8)


def test_bank_word_matches_case_and_skips_odd_words():
    bank = {"the": [_glyph("the"), _glyph("The")], "it": [_glyph("it")]}
    rng = random.Random(0)
    assert _bank_word(bank, "the", rng).char == "the"
    assert _bank_word(bank, "The", rng).char == "The"
    assert _bank_word(bank, "It", rng) is None   # no capital copy written
    assert _bank_word(bank, "THE", rng) is None  # all capitals: letter by letter
    assert _bank_word(bank, "of", rng) is None
    assert _bank_word(None, "the", rng) is None


def test_render_uses_whole_words(word_profile, style):
    both = StyleProfile(name="both", glyphs=style.glyphs, words=word_profile.words)
    text = "the data of the user is in the file"
    with_words = np.asarray(render_text(text, both, RenderOptions(seed=3), dpi=100)[0])
    letters = np.asarray(render_text(text, both, RenderOptions(seed=3, real_words=False), dpi=100)[0])
    same = np.asarray(render_text(text, style, RenderOptions(seed=3), dpi=100)[0])
    assert not np.array_equal(with_words, letters)
    assert np.array_equal(letters, same)  # switched off = exactly as before


# --- API -----------------------------------------------------------------------
@pytest.fixture(scope="module")
def logged_in():
    r = client.post("/api/auth/register", json={"email": "words@test.dev", "password": "password123"})
    assert r.status_code == 201, r.text
    yield
    client.post("/api/auth/logout")


def _files(paths):
    return [("files", (p.name, p.read_bytes(), "image/png")) for p in paths]


def test_word_sheet_download():
    r = client.get("/api/template/words")
    assert r.status_code == 200 and r.content.startswith(b"%PDF")


def test_upload_words_then_letters_keeps_both(logged_in, fake_word_scans, fake_scans):
    r = client.post("/api/styles", files=_files(fake_word_scans), data={"name": "words first"})
    assert r.status_code == 201, r.text
    body = r.json()
    sid, n_words = body["style_id"], body["word_count"]
    assert n_words == len(get_word_layout()[0]) and body["glyph_count"] == 0

    r = client.post(f"/api/styles/{sid}/template", files=_files(fake_scans))
    assert r.status_code == 200, r.text
    assert r.json()["glyph_count"] == 231 and r.json()["word_count"] == n_words  # words kept

    detail = client.get(f"/api/styles/{sid}").json()
    assert detail["word_count"] == n_words and len(detail["words"]) == n_words
    f = detail["words"][0]["file"]
    assert client.get(f"/api/styles/{sid}/words/{f}").headers["content-type"] == "image/png"
    assert client.get(f"/api/styles/{sid}/words/../meta.json").status_code == 404
    assert any(s["style_id"] == sid and s["word_count"] == n_words for s in client.get("/api/styles").json())
