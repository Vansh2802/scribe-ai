"""
Segmentation: scanned/photographed template pages -> glyph images.

Pipeline per image:
  1. grayscale
  2. find the 4 black corner markers
  3. perspective-warp to a canonical 300 DPI page (so charset layout mm -> px)
  4. read the page-code squares to know which template page this is
     (letter pages come first, then the word-sheet pages, then the
     assignment word page)
  5. for every box: crop, find ink, build an RGBA glyph with soft alpha.
     On a word page each box holds a whole word instead of one letter.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from app import config
from app.core.charset import (CHARSET, BoxSpec, extra_page, get_extra_layout, get_layout, get_word_layout,
                              is_word_page, mm_to_px)
from app.core.images import load_pages
from app.core.learn import core_band, snap_pen
from app.core.style_store import Glyph, StyleProfile

log = logging.getLogger(__name__)
DPI = config.SCAN_DPI


class MarkerNotFoundError(ValueError):
    """Raised when the 4 corner squares cannot be found in an image."""


def _px(mm: float) -> float:
    return mm_to_px(mm, DPI)


def canonical_size() -> tuple[int, int]:
    """(width, height) in px of the deskewed page."""
    w, h = config.PAGE_SIZES_MM[config.TEMPLATE_PAGE]
    return round(_px(w)), round(_px(h))


def _marker_centres_px() -> np.ndarray:
    """Where the marker centres SHOULD be on the canonical page (TL, TR, BL, BR)."""
    s = config.MARKER_SIZE_MM / 2
    return np.float32([[_px(x + s), _px(y + s)] for x, y in config.MARKER_POSITIONS_MM])


def load_image(path_or_bytes: Path | bytes) -> np.ndarray:
    """Load an image (path or raw bytes) as a BGR numpy array."""
    if isinstance(path_or_bytes, (bytes, bytearray)):
        data = np.frombuffer(path_or_bytes, np.uint8)
    else:
        data = np.fromfile(str(path_or_bytes), np.uint8)  # works with non-ASCII Windows paths
    img = cv2.imdecode(data, cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("Could not decode image. Upload a JPG or PNG photo/scan.")
    return img


def find_markers(gray: np.ndarray) -> np.ndarray:
    """Return the 4 marker centres in the image as float32 [TL, TR, BL, BR].

    Strategy: Otsu threshold -> external contours -> keep solid, square-ish,
    reasonably sized blobs -> for each image corner pick the candidate nearest
    to it.
    """
    h, w = gray.shape
    blur = cv2.GaussianBlur(gray, (5, 5), 0)
    _, binary = cv2.threshold(blur, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    contours, _ = cv2.findContours(binary, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)

    img_area = h * w
    candidates = []  # (cx, cy, area)
    for c in contours:
        area = cv2.contourArea(c)
        if not (config.MARKER_MIN_AREA_FRAC * img_area < area < config.MARKER_MAX_AREA_FRAC * img_area):
            continue
        (cx, cy), (rw, rh), _ = cv2.minAreaRect(c)
        if rw == 0 or rh == 0:
            continue
        if abs(rw / rh - 1) > config.MARKER_MAX_ASPECT_DIFF:
            continue
        if area / (rw * rh) < config.MARKER_MIN_FILL:
            continue
        candidates.append((cx, cy, area))

    if len(candidates) < 4:
        raise MarkerNotFoundError(
            "Could not find the 4 corner squares. Make sure all 4 corner squares are "
            "visible, the page is flat and well lit, and nothing covers them.")

    # The page-code squares are smaller than markers: drop anything much smaller
    # than the biggest candidates.
    candidates.sort(key=lambda c: c[2], reverse=True)
    ref_area = candidates[min(3, len(candidates) - 1)][2]
    candidates = [c for c in candidates if c[2] > 0.5 * ref_area]

    corners = [(0, 0), (w, 0), (0, h), (w, h)]
    found = []
    for (kx, ky) in corners:
        best = min(candidates, key=lambda c: (c[0] - kx) ** 2 + (c[1] - ky) ** 2)
        found.append(best[:2])
    if len({tuple(f) for f in found}) < 4:
        raise MarkerNotFoundError(
            "Corner squares are ambiguous. Make sure all 4 corner squares are visible.")
    return np.float32(found)


def deskew(img: np.ndarray) -> np.ndarray:
    """Warp a photo of a template page onto the canonical 300 DPI page."""
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    src = find_markers(gray)
    M = cv2.getPerspectiveTransform(src, _marker_centres_px())
    return cv2.warpPerspective(img, M, canonical_size(), flags=cv2.INTER_CUBIC,
                               borderValue=(255, 255, 255))


def read_page_code(page_img: np.ndarray) -> int | None:
    """Read the 0-based page index from the filled page-code squares."""
    gray = cv2.cvtColor(page_img, cv2.COLOR_BGR2GRAY)
    value = 0
    inset = config.PAGE_CODE_SIZE_MM * 0.25
    for bit, (sx, sy) in enumerate(config.PAGE_CODE_SLOTS_MM):
        x0, y0 = int(_px(sx + inset)), int(_px(sy + inset))
        x1 = int(_px(sx + config.PAGE_CODE_SIZE_MM - inset))
        y1 = int(_px(sy + config.PAGE_CODE_SIZE_MM - inset))
        if gray[y0:y1, x0:x1].mean() < 110:  # mostly dark = filled
            value |= 1 << bit
    page = value - 1
    return page if 0 <= page <= extra_page() else None


@dataclass
class BoxResult:
    """Outcome of processing one box."""
    glyph: Glyph | None
    touched_border: bool


def extract_glyph(page_img: np.ndarray, box: BoxSpec) -> BoxResult:
    """Crop one box from the deskewed page and turn its ink into an RGBA glyph."""
    m = config.BOX_INNER_MARGIN_MM
    x0, y0 = int(_px(box.x_mm + m)), int(_px(box.y_mm + m))
    x1, y1 = int(_px(box.x_mm + box.w_mm - m)), int(_px(box.y_mm + box.h_mm - m))
    crop = page_img[y0:y1, x0:x1]
    gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY).astype(np.float32)

    # Paper brightness = bright percentile (robust to lighting differences).
    paper = float(np.percentile(gray, 90))
    darkness = paper - gray  # how much darker than paper each pixel is

    # Hard mask: clearly ink. Light-gray guide line / border remnants fall below.
    mask = (darkness > config.INK_CONTRAST_THRESHOLD).astype(np.uint8)
    # Remove tiny specks (noise, dust, dots of the guide line).
    n, labels, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    keep = np.zeros_like(mask)
    for i in range(1, n):
        if stats[i, cv2.CC_STAT_AREA] >= config.MIN_COMPONENT_AREA_PX:
            keep[labels == i] = 1
    if keep.sum() < config.MIN_GLYPH_INK_PX:
        return BoxResult(None, False)

    b = config.BORDER_TOUCH_PX
    touched = bool(keep[:b].any() or keep[-b:].any() or keep[:, :b].any() or keep[:, -b:].any())

    # Soft alpha: proportional to darkness, but only near real ink strokes
    # (dilated mask), so anti-aliased edges survive and the guide line does not.
    ink_level = float(np.percentile(darkness[keep == 1], 90))
    alpha = np.clip(darkness / max(ink_level, 1.0), 0, 1)
    near = cv2.dilate(keep, np.ones((3, 3), np.uint8), iterations=2)
    alpha = alpha * near

    # Pen colour = median colour of the solid ink pixels. Each channel is
    # divided by the paper's own colour first, so a warm lamp or a shadow
    # doesn't tint the ink (white paper -> 255 in every channel).
    core = (keep == 1) & (darkness > 0.6 * ink_level)
    if not core.any():
        core = keep == 1
    paper_bgr = np.percentile(crop.reshape(-1, 3), 90, axis=0).clip(1, None)
    b_, g_, r_ = (int(min(255, np.median(crop[:, :, i][core]) * 255 / paper_bgr[i])) for i in range(3))

    # Trim to ink bounding box (+ small pad).
    ys, xs = np.nonzero(keep)
    p = config.GLYPH_PAD_PX
    ty0, ty1 = max(ys.min() - p, 0), min(ys.max() + p + 1, crop.shape[0])
    tx0, tx1 = max(xs.min() - p, 0), min(xs.max() + p + 1, crop.shape[1])
    a = (alpha[ty0:ty1, tx0:tx1] * 255).astype(np.uint8)
    rgba = np.zeros((*a.shape, 4), np.uint8)
    rgba[..., 0], rgba[..., 1], rgba[..., 2], rgba[..., 3] = r_, g_, b_, a

    # Baseline position inside the trimmed glyph (from the layout, not guessed).
    baseline_in_crop = _px(box.baseline_y_mm) - y0
    baseline_offset = int(round(baseline_in_crop - ty0))
    glyph = Glyph(box.char, box.variant, Image.fromarray(rgba, "RGBA"), baseline_offset)
    return BoxResult(glyph, touched)


def _draw_debug(page_img: np.ndarray, boxes: list[BoxSpec], found: set[tuple[str, int]]) -> np.ndarray:
    """Overlay detected markers and box crops on the deskewed page."""
    dbg = page_img.copy()
    for cx, cy in _marker_centres_px():
        cv2.circle(dbg, (int(cx), int(cy)), 40, (0, 0, 255), 6)
    m = config.BOX_INNER_MARGIN_MM
    for b in boxes:
        colour = (0, 180, 0) if (b.char, b.variant) in found else (0, 0, 255)
        cv2.rectangle(dbg, (int(_px(b.x_mm + m)), int(_px(b.y_mm + m))),
                      (int(_px(b.x_mm + b.w_mm - m)), int(_px(b.y_mm + b.h_mm - m))), colour, 3)
        y = int(_px(b.baseline_y_mm))
        cv2.line(dbg, (int(_px(b.x_mm)), y), (int(_px(b.x_mm + b.w_mm)), y), (255, 120, 0), 1)
    return dbg


def process_scan(images: list[Path | bytes], name: str = "My handwriting",
                 debug_dir: Path | None = None, extra_words: list[str] | None = None) -> StyleProfile:
    """Turn 1..N scanned template pages into a StyleProfile (not yet saved).

    `extra_words` is the word list of the assignment word page the user last
    downloaded (stored with the style); without it that page is skipped.
    Raises MarkerNotFoundError / ValueError with a user-friendly message.
    """
    boxes = get_layout()[0] + get_word_layout()[0] + get_extra_layout(extra_words or [])[0]
    glyphs: list[Glyph] = []
    words: list[Glyph] = []
    warnings: list[str] = []
    seen_pages: set[int] = set()

    # Expand PDFs into their pages so every item below is one page image.
    page_imgs: list[tuple[str, np.ndarray]] = []
    for i, src in enumerate(images):
        label = Path(src).name if isinstance(src, (str, Path)) else f"upload {i + 1}"
        pages = load_pages(src, dpi=DPI)
        for j, img in enumerate(pages):
            page_imgs.append((f"{label} p{j + 1}" if len(pages) > 1 else label, img))

    for i, (label, img) in enumerate(page_imgs):
        try:
            page_img = deskew(img)
        except MarkerNotFoundError as e:
            raise MarkerNotFoundError(f"{label}: {e}") from e

        page = read_page_code(page_img)
        if page is None:
            page = i
            warnings.append(f"{label}: page number squares unreadable, assuming page {i + 1}.")
        if page == extra_page() and not extra_words:
            warnings.append(f"{label}: this is an assignment word page, but this style has none waiting. "
                            "Make the page from the Convert tab with the same style, then upload it.")
            continue
        if page in seen_pages:
            warnings.append(f"{label}: page {page + 1} uploaded twice; using both.")
        seen_pages.add(page)
        log.info("%s detected as template page %d", label, page + 1)

        found: set[tuple[str, int]] = set()
        for b in (b for b in boxes if b.page == page):
            res = extract_glyph(page_img, b)
            if res.glyph:
                (words if is_word_page(page) else glyphs).append(res.glyph)
                found.add((b.char, b.variant))
            if res.touched_border:
                warnings.append(f"Box {b.variant + 1} for '{b.char}' touched the border.")

        if debug_dir is not None:
            debug_dir.mkdir(parents=True, exist_ok=True)
            out = debug_dir / f"debug_page{page + 1}.png"
            cv2.imwrite(str(out), _draw_debug(page_img, [b for b in boxes if b.page == page], found))
            log.info("Debug image written: %s", out)

    if glyphs or words:
        _set_pen_colour(glyphs + words)
    have = {g.char for g in glyphs}
    missing = [c for c in CHARSET if c not in have] if glyphs else []
    return StyleProfile(name=name, glyphs=glyphs, missing_chars=missing, warnings=warnings,
                        words=normalise_words(words))


def normalise_words(words: list[Glyph]) -> list[Glyph]:
    """Scale the words so their typical x-height is config.WORD_BANK_X_HEIGHT px.

    The x-height of a word is the dense middle band of its ink (as for notes).
    One factor for ALL words, from the median: measuring short words like
    "The" or "it" one by one is unreliable, and the small size differences
    between words are real and worth keeping.
    """
    if not words:
        return []
    bands = [core_band((np.asarray(w.image)[..., 3] > 128).astype(np.uint8))[0] for w in words]
    median = float(np.median([b for b in bands if b > 0] or [config.WORD_BANK_X_HEIGHT]))
    k = config.WORD_BANK_X_HEIGHT / median
    out = []
    for w in words:
        size = (max(1, round(w.image.width * k)), max(1, round(w.image.height * k)))
        out.append(Glyph(w.char, w.variant, w.image.resize(size, Image.LANCZOS), round(w.baseline_offset * k)))
    return out


def _set_pen_colour(glyphs: list[Glyph]) -> None:
    """Give every glyph the colour of the real pen.

    Photos make ink look paler and greyer than it is, so the typical measured
    colour is snapped to the nearest common pen (same rule as for notes).
    """
    cols = np.array([np.asarray(g.image)[..., :3].reshape(-1, 3)[0] for g in glyphs])
    r, g, b = (int(np.median(cols[:, i])) for i in range(3))
    _, (pr, pg, pb) = snap_pen((r, g, b))
    for gl in glyphs:
        rgba = np.asarray(gl.image).copy()
        rgba[..., 0], rgba[..., 1], rgba[..., 2] = pr, pg, pb
        gl.image = Image.fromarray(rgba, "RGBA")
