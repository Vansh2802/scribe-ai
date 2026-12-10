"""Tests for habit learning, PDF loading, mistakes and the AI glyph model.

Free handwriting pages are synthesised with the renderer itself: we render a
paragraph with KNOWN settings and check the learner measures them roughly back.
"""
import io
import random

import cv2
import numpy as np
import pytest
from PIL import Image

from app import config
from app.core import glyph_model
from app.core.images import load_pages
from app.core.learn import learn_habits
from app.core.render import _make_typo, render_text
from app.core.style_store import StyleProfile
from app.models.schemas import RenderOptions

TEXT = ("the quick brown fox jumps over the lazy dog while seven wizards quietly box jumping "
        "frogs near the old mill and every student writes notes about arrays pointers loops "
        "and functions before the exam starts tomorrow morning in the main hall ") * 2


def _page(style, **opts) -> np.ndarray:
    img = render_text(TEXT, style, RenderOptions(seed=3, paper="plain", **opts), dpi=150)[0]
    return cv2.cvtColor(np.asarray(img), cv2.COLOR_RGB2BGR)


def _pdf_bytes(images: list[np.ndarray]) -> bytes:
    pil = [Image.fromarray(cv2.cvtColor(i, cv2.COLOR_BGR2RGB)) for i in images]
    buf = io.BytesIO()
    pil[0].save(buf, "PDF", save_all=True, append_images=pil[1:], resolution=150)
    return buf.getvalue()


def test_load_pages_png_and_pdf(style):
    page = _page(style)
    ok, png = cv2.imencode(".png", page)
    assert len(load_pages(png.tobytes())) == 1
    assert len(load_pages(_pdf_bytes([page, page]))) == 2
    with pytest.raises(ValueError):
        load_pages(b"definitely not an image")


def test_learner_finds_words_and_ink(style):
    report, debug = learn_habits([_page(style)])
    assert report.words > 30 and report.lines >= 4
    r, g, b = report.ink_rgb
    assert b > r  # blue pen from the fake scans
    assert len(debug) == 1
    assert report.habits["crossout_rate"] < 0.05  # nothing was crossed out


def test_learner_sees_wider_word_gaps(style):
    narrow = learn_habits([_page(style, variation=0.0)])[0].habits["word_gap_ratio"]
    style_wide = StyleProfile(name="w", glyphs=style.glyphs, style_id="",
                              habits={**config.DEFAULT_HABITS, "word_gap_ratio": 2.0})
    wide = learn_habits([_page(style_wide, variation=0.0)])[0].habits["word_gap_ratio"]
    assert wide > narrow * 1.3


def test_learner_detects_crossed_out_words(style):
    messy = StyleProfile(name="m", glyphs=style.glyphs, style_id="",
                         habits={**config.DEFAULT_HABITS, "crossout_rate": 0.06})
    page = _page(messy, mistakes=True)
    assert learn_habits([page])[0].habits["crossout_rate"] > 0


def test_blank_pages_fall_back_to_defaults():
    blank = np.full((800, 600, 3), 255, np.uint8)
    report, _ = learn_habits([blank])
    assert report.habits == config.DEFAULT_HABITS
    assert report.notes


def test_typos_are_different_words():
    rng = random.Random(0)
    for w in ["pointer", "array", "the", "go"]:
        assert _make_typo(w, rng) != w


def test_samples_only_style_renders_with_font(style):
    s = StyleProfile(name="habits only", glyphs=[], habits=dict(config.DEFAULT_HABITS))
    pages = render_text("hello world", s, RenderOptions(seed=1), dpi=72)
    assert np.asarray(pages[0]).min() < 120


@pytest.mark.skipif(not glyph_model.torch_available(), reason="PyTorch not installed")
def test_glyph_model_trains_and_generates(style, tmp_path):
    path = tmp_path / "m.pt"
    info = glyph_model.train(style, path, epochs=3)
    assert path.exists() and info["chars"] == 77
    gen = glyph_model.GlyphGenerator(path, (20, 30, 120))
    g = gen.sample("a", random.Random(0))
    # after 3 epochs the image may be faint/empty; it just must not crash
    assert g is None or g.image.mode == "RGBA"


def test_glyph_framing_roundtrip(style):
    frame = glyph_model.default_frame()
    g = next(x for x in style.glyphs if x.char == "g")
    arr = glyph_model.glyph_to_array(g, frame)
    back = glyph_model.array_to_glyph(arr, "g", (0, 0, 0), frame)
    # descender survives: part of the glyph is below the baseline
    assert back.image.height - back.baseline_offset > 5
