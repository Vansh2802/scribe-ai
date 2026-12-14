"""Joined writing (cursive prototype): anchors, connectors and the render option."""
import numpy as np
from PIL import Image, ImageDraw

from app import config
from app.core import joins
from app.core.render import render_text
from app.models.schemas import RenderOptions


def _ink(img: Image.Image) -> int:
    """Number of clearly inked pixels on a page."""
    return int((np.asarray(img.convert("L")) < 160).sum())


def test_can_join_only_lowercase_pairs():
    assert joins.can_join("a", "b")
    assert not joins.can_join("A", "b")
    assert not joins.can_join("a", "1")
    assert not joins.can_join("a", ".")


def test_pen_width_is_measured_from_letters(style):
    w = joins.pen_width(style.glyphs)
    assert 1.5 < w < 30  # glyph px at 300 DPI


def test_anchors_on_a_simple_letter():
    # A "u": two downstrokes joined at the bottom, baseline at y=50, x-height 40.
    img = Image.new("RGBA", (60, 60), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.line([(10, 10), (10, 48), (50, 48), (50, 10)], fill=(0, 0, 0, 255), width=4)
    entry, exit_ = joins.anchors(img, baseline=50, xh=40, char="u")
    assert entry[0] < 20 and exit_[0] > 40       # left edge in, right edge out
    assert entry[1] > 40 and exit_[1] > 40       # "u" joins at the baseline
    entry_top, _ = joins.anchors(img, baseline=50, xh=40, char="u", prev_char="o")
    assert entry_top[1] < 20                     # after "o" the stroke stays high


def test_connector_draws_only_for_sensible_gaps():
    page = Image.new("RGBA", (200, 100), (255, 255, 255, 255))
    joins.draw_connector(page, (50, 60), (80, 40), width=3, xh=40, colour=(0, 0, 0))
    assert _ink(page) > 20
    for start, end in [((80, 60), (50, 60)), ((10, 60), (190, 60))]:  # backwards, too far
        blank = Image.new("RGBA", (200, 100), (255, 255, 255, 255))
        joins.draw_connector(blank, start, end, width=3, xh=40, colour=(0, 0, 0))
        assert _ink(blank) == 0


def test_joined_option_adds_strokes(style):
    o = dict(seed=3, variation=0, paper="plain")
    plain = render_text("minimum", style, RenderOptions(**o), dpi=150)[0]
    joined = render_text("minimum", style, RenderOptions(**o, joined=True), dpi=150)[0]
    assert _ink(joined) > _ink(plain)


def test_nothing_to_join_changes_nothing(style):
    o = dict(seed=3, variation=0.5, paper="plain")
    a = render_text("A1. B2!", style, RenderOptions(**o), dpi=100)[0]
    b = render_text("A1. B2!", style, RenderOptions(**o, joined=True), dpi=100)[0]
    assert np.array_equal(np.asarray(a), np.asarray(b))


def test_joined_is_off_by_default():
    assert RenderOptions().joined is False
    assert config.JOIN_MAX_GAP_XH > config.JOIN_EXTRA_GAP_XH
