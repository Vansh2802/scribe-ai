"""Tests for scan segmentation and style storage."""
import numpy as np
import pytest

from app.core import style_store
from app.core.charset import CHARSET
from app.core.segment import MarkerNotFoundError, process_scan


def test_all_glyphs_found(style):
    assert style.missing_chars == []
    assert len(style.glyphs) == len(CHARSET) * 3


def test_glyphs_are_transparent_rgba(style):
    g = style.glyphs[0]
    a = np.asarray(g.image)
    assert g.image.mode == "RGBA"
    assert a[..., 3].min() == 0           # transparent background
    assert a[..., 3].max() > 200          # solid ink
    assert 0 < np.mean(a[..., 3] > 0) < 1  # soft-ish, not filled


def test_descender_hangs_below_baseline(style):
    g = next(g for g in style.glyphs if g.char == "g")
    a = next(g for g in style.glyphs if g.char == "a")
    assert g.image.height - g.baseline_offset > 15   # below the line
    assert a.image.height - a.baseline_offset < 15   # sits on the line


def test_blue_pen_colour_kept(style):
    a = np.asarray(style.glyphs[0].image)
    r, g, b = a[a[..., 3] > 200][:, :3].mean(axis=0)
    assert b > r + 40


def test_missing_chars_reported(tmp_path):
    from make_fake_scan import make_fake_scans
    scans = make_fake_scans(tmp_path, seed=3, skip={"A", "B", "?"})
    profile = process_scan(scans, "partial")
    assert set(profile.missing_chars) == {"A", "B", "?"}


def test_blank_image_raises_marker_error():
    import cv2
    blank = np.full((1000, 800, 3), 255, np.uint8)
    ok, buf = cv2.imencode(".png", blank)
    with pytest.raises(MarkerNotFoundError, match="corner squares"):
        process_scan([buf.tobytes()])


def test_store_roundtrip(style):
    loaded = style_store.load_style(style.style_id)
    assert len(loaded.glyphs) == len(style.glyphs)
    assert any(s["style_id"] == style.style_id for s in style_store.list_styles())
    meta = style_store.load_meta(style.style_id)
    assert meta["avg_x_height"] > 0
    with pytest.raises(ValueError):
        style_store.style_dir("../evil")
