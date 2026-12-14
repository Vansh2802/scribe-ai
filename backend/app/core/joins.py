"""
Joined writing, CPU prototype: link neighbouring lowercase letters with a
short pen stroke so a word looks written in one go.

This is geometry, not a learned cursive model. For each pair of letters:
  1. EXIT of the left letter: an ink point on its right edge, near the
     baseline (or near the x-height top for letters like o, v, w).
  2. ENTRY of the right letter: an ink point on its left edge, near the
     x-height top for round letters (a, c, d, o ...) or when the left letter
     left from the top (o-v, w-a ...), else near the baseline.
  3. Draw a smooth curve (quadratic Bezier) between them with the same pen
     width and colour as the letters.

Pen width is measured from the user's own letters with a distance transform:
every ink pixel gets its distance to the nearest paper pixel, and the
thickest parts of the strokes are about half a pen width from the edge.
"""
from __future__ import annotations

import cv2
import numpy as np
from PIL import Image, ImageDraw

from app import config
from app.core.style_store import Glyph

Point = tuple[float, float]

_LOWER = set("abcdefghijklmnopqrstuvwxyz")


def can_join(left: str, right: str) -> bool:
    """Only plain lowercase letters are joined (no capitals, digits or punctuation)."""
    return left in _LOWER and right in _LOWER


def pen_width(glyphs: list[Glyph]) -> float:
    """Typical stroke width of the letters, in glyph (300 DPI) pixels."""
    widths = []
    for g in glyphs[:40]:
        mask = (np.asarray(g.image.getchannel("A")) > 100).astype(np.uint8)
        if mask.sum() < 20:
            continue
        dist = cv2.distanceTransform(mask, cv2.DIST_L2, 3)
        widths.append(2 * np.percentile(dist[mask > 0], 90))
    return float(np.median(widths)) if widths else config.JOIN_DEFAULT_PEN_PX


def _pick(mask: np.ndarray, baseline: float, xh: float, from_right: bool, top: bool) -> Point | None:
    """One ink point on the left/right edge of a letter, inside its x-height band."""
    y0, y1 = max(0, int(baseline - xh)), min(mask.shape[0], int(baseline + 1))
    band = mask[y0:y1]
    cols = np.flatnonzero(band.any(axis=0))
    if cols.size == 0:
        return None
    zone = max(1, int(config.JOIN_ANCHOR_ZONE_XH * xh))
    if from_right:
        lo, hi = max(0, cols[-1] - zone), cols[-1] + 1
    else:
        lo, hi = cols[0], cols[0] + zone
    ys, xs = np.nonzero(band[:, lo:hi])
    y = ys.min() if top else ys.max()  # highest or lowest ink row there...
    row = xs[ys == y]
    x = row.max() if from_right else row.min()  # ...and its outermost pixel
    return float(x + lo), float(y + y0)


def anchors(img: Image.Image, baseline: float, xh: float, char: str,
            prev_char: str = "") -> tuple[Point | None, Point | None]:
    """(entry, exit) points of a placed letter, in the image's own pixels.

    A stroke that left the previous letter high (after o, v, w, b) stays high,
    so it also enters this letter at the top.
    """
    mask = np.asarray(img.getchannel("A")) > 100
    # (careful: "" in "bovw" is True in Python, so check prev_char is non-empty)
    enter_top = char in config.JOIN_TOP_ENTRY or (prev_char != "" and prev_char in config.JOIN_TOP_EXIT)
    entry = _pick(mask, baseline, xh, from_right=False, top=enter_top)
    exit_ = _pick(mask, baseline, xh, from_right=True, top=char in config.JOIN_TOP_EXIT)
    return entry, exit_


def draw_connector(page: Image.Image, start: Point, end: Point, width: float, xh: float,
                   colour: tuple[int, int, int], opacity: float = 1.0) -> None:
    """Draw a smooth pen stroke from `start` to `end` onto an RGBA page."""
    (x0, y0), (x2, y2) = start, end
    if x2 - x0 < 1 or x2 - x0 > config.JOIN_MAX_GAP_XH * xh:
        return  # overlapping, or too far apart to look like one stroke
    # Control point: halfway across, at the lower of the two ends, plus a small
    # dip -> the stroke runs along the baseline and then rises into the letter.
    cx, cy = (x0 + x2) / 2, max(y0, y2) + config.JOIN_SAG_XH * xh
    steps = max(6, int((x2 - x0) / 2))
    t = np.linspace(0, 1, steps)
    xs = (1 - t) ** 2 * x0 + 2 * (1 - t) * t * cx + t ** 2 * x2
    ys = (1 - t) ** 2 * y0 + 2 * (1 - t) * t * cy + t ** 2 * y2

    # Draw on a small patch at JOIN_SUPERSAMPLE x size, then shrink it: smooth edges.
    pad = width + 2
    left, top = int(xs.min() - pad), int(ys.min() - pad)
    w, h = int(xs.max() + pad) - left + 1, int(ys.max() + pad) - top + 1
    if left < 0 or top < 0 or left + w > page.width or top + h > page.height:
        return  # would fall off the page
    k = config.JOIN_SUPERSAMPLE
    patch = Image.new("L", (w * k, h * k), 0)
    pts = [((x - left) * k, (y - top) * k) for x, y in zip(xs, ys)]
    pen = max(1, round(width * k))
    draw = ImageDraw.Draw(patch)
    draw.line(pts, fill=int(255 * opacity), width=pen, joint="curve")
    for px, py in (pts[0], pts[-1]):  # round pen tips
        draw.ellipse((px - pen / 2, py - pen / 2, px + pen / 2, py + pen / 2), fill=int(255 * opacity))
    alpha = patch.resize((w, h), Image.LANCZOS)
    stroke = Image.new("RGBA", (w, h), (*colour, 0))
    stroke.putalpha(alpha)
    page.alpha_composite(stroke, (left, top))
