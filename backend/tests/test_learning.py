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


def _phone_photo(style) -> np.ndarray:
    """A ruled notebook page as a phone would photograph it indoors: warm
    light, a shadow across the page and a red tick from the teacher."""
    img = render_text(TEXT, style, RenderOptions(seed=4, paper="ruled"), dpi=150)[0]
    page = np.asarray(img).astype(np.float32)[..., ::-1].copy()  # RGB -> BGR
    h, w = page.shape[:2]
    shade = np.linspace(1.0, 0.6, w)[None, :, None]  # darker towards the right
    warm = np.array([0.72, 0.85, 1.0])[None, None, :]  # less blue, more red (B, G, R)
    page = page * shade * warm
    cv2.line(page, (int(w * 0.3), int(h * 0.5)), (int(w * 0.8), int(h * 0.35)), (40, 40, 200), 3)
    return np.clip(page, 0, 255).astype(np.uint8)


def test_learner_handles_phone_photos(style):
    report, _ = learn_habits([_phone_photo(style)])
    r, g, b = report.ink_rgb
    assert b > r  # the blue pen, not the warm paper or the red tick
    assert report.words > 30
    assert report.habits["crossout_rate"] < 0.03  # ruled lines are not strike-throughs
    assert report.habits["line_tilt_deg"] < 1.5


def test_words_are_never_split_over_two_lines(style, monkeypatch):
    """A slanted letter's image can stick out past its spacing. That must not
    push the end of a word onto the next line ("do" / "g")."""
    from app.core import render
    from app.core.learn import find_words, ink_mask

    real_prepare = render._prepare

    def overhanging(*args, **kwargs):
        p = real_prepare(*args, **kwargs)
        wider = Image.new("RGBA", (p.image.width + 40, p.image.height), (0, 0, 0, 0))
        wider.paste(p.image, (0, 0))
        p.image = wider  # 40 px of transparent overhang, spacing unchanged
        return p

    monkeypatch.setattr(render, "_prepare", overhanging)
    text = " ".join(["mmmmmm"] * 60)
    img = render.render_text(text, style, RenderOptions(seed=1, variation=0, paper="plain"), dpi=150)[0]
    mask, _ = ink_mask(cv2.cvtColor(np.asarray(img), cv2.COLOR_RGB2BGR))
    widths = sorted(w.w for w in find_words(mask)[0])
    assert widths[0] > 0.8 * np.median(widths)  # a split word would leave a short piece


def test_pen_colour_snaps_to_a_common_pen():
    from app.core.learn import snap_pen

    assert snap_pen((68, 73, 91))[0] == "blue"     # washed-out blue from a warm photo
    assert snap_pen((40, 40, 42))[0] == "black"
    assert snap_pen((150, 40, 50))[0] == "red"
    assert snap_pen((40, 110, 60))[0] == "green"
