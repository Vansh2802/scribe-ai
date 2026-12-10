"""Tests for paper backgrounds and text rendering."""
import numpy as np
import pytest

from app.core.paper import make_paper
from app.core.render import render_text, save_pdf, save_png
from app.models.schemas import RenderOptions


@pytest.mark.parametrize("kind", ["ruled", "plain", "grid"])
def test_paper_kinds(kind):
    img, lines = make_paper(kind, dpi=72)
    assert img.mode == "RGBA" and len(lines) > 10
    assert lines == sorted(lines)


def test_render_single_page(style):
    pages = render_text("The quick brown fox.", style, RenderOptions(seed=1), dpi=100)
    assert len(pages) == 1
    assert np.asarray(pages[0]).min() < 100  # some ink drawn


def test_seed_is_reproducible(style):
    o = RenderOptions(seed=5)
    a = np.asarray(render_text("hello world", style, o, dpi=72)[0])
    b = np.asarray(render_text("hello world", style, o, dpi=72)[0])
    assert (a == b).all()


def test_long_text_makes_multiple_pages(style):
    text = "\n\n".join(["lorem ipsum dolor sit amet " * 8] * 12)
    assert len(render_text(text, style, RenderOptions(seed=1), dpi=60)) >= 2


def test_missing_and_unknown_chars_do_not_crash(style):
    pages = render_text("Ünïcode ✓ ~ {}", style, RenderOptions(), dpi=72)
    assert pages


def test_ink_override(style):
    page = render_text("mmmm", style, RenderOptions(ink_color="#ff0000", variation=0, seed=1), dpi=100)[0]
    a = np.asarray(page).reshape(-1, 3).astype(int)
    reddish = (a[:, 0] > 150) & (a[:, 1] < 80) & (a[:, 2] < 80)
    assert reddish.sum() > 50


def test_export_helpers(style, tmp_path):
    pages = render_text("hi", style, dpi=72)
    assert save_png(pages, tmp_path)[0].exists()
    assert save_pdf(pages, tmp_path / "x.pdf").read_bytes().startswith(b"%PDF")
