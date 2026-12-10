"""
Rendering: typed text + style profile -> handwritten page images.

Coordinates:
  * Glyph images in a style are in scan pixels (300 DPI).
  * Pages are drawn at `dpi` (config.RENDER_DPI by default).
  * `scale` converts glyph pixels to page pixels so the style's average
    x-height matches the requested size.

Natural variation (everything multiplied by options.variation, 0..1):
  random variant (never the same one twice in a row), size + rotation jitter,
  baseline jitter + slow sine drift, letter/word spacing jitter, per-word opacity.
"""
from __future__ import annotations

import logging
import math
import random
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image, ImageFont

from app import config
from app.core.charset import mm_to_px
from app.core.paper import make_paper
from app.core.style_store import Glyph, StyleProfile
from app.models.schemas import RenderOptions

log = logging.getLogger(__name__)


@dataclass
class Placed:
    """A glyph ready to paste: final image + where its baseline is."""
    image: Image.Image
    baseline: float   # px from top of image to baseline
    advance: float    # horizontal space it takes (image width + letter gap)


def _hex_to_rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def _style_ink_rgb(style: StyleProfile) -> tuple[int, int, int]:
    """Typical pen colour of the style (used for fallback characters)."""
    cols = []
    for g in style.glyphs[:30]:
        a = np.asarray(g.image)
        mask = a[..., 3] > 128
        if mask.any():
            cols.append(a[mask][:, :3].mean(axis=0))
    return tuple(int(c) for c in np.mean(cols, axis=0)) if cols else config.DEFAULT_INK_RGB


def _load_fallback_font(size: int) -> ImageFont.ImageFont:
    for name in config.FALLBACK_FONTS:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


class GlyphSource:
    """Looks up glyph variants for a character, with fallbacks. Never fails."""

    def __init__(self, style: StyleProfile) -> None:
        self.by_char = style.by_char()
        self.x_height = style.avg_x_height
        self.ink = _style_ink_rgb(style)
        self.last_variant: dict[str, int] = {}
        self._font_cache: dict[str, Glyph] = {}
        self.warned: set[str] = set()

    def _font_glyph(self, ch: str) -> Glyph:
        """Render a character with a normal font, sized to the style."""
        if ch not in self._font_cache:
            font = _load_fallback_font(max(8, int(self.x_height / 0.5)))
            l, t, r, b = font.getbbox(ch, anchor="ls")  # t is negative (above baseline)
            w, h = max(1, r - l + 4), max(1, b - t + 4)
            mask = Image.new("L", (w, h), 0)
            from PIL import ImageDraw
            ImageDraw.Draw(mask).text((2 - l, 2 - t), ch, fill=255, font=font, anchor="ls")
            img = Image.new("RGBA", (w, h), (*self.ink, 0))
            img.putalpha(mask)
            self._font_cache[ch] = Glyph(ch, 0, img, int(2 - t))
        return self._font_cache[ch]

    def get(self, ch: str, rng: random.Random) -> tuple[Glyph, float]:
        """Return (glyph, extra scale factor) for a character."""
        variants = self.by_char.get(ch)
        extra = 1.0
        if not variants and ch.isalpha():
            other = ch.lower() if ch.isupper() else ch.upper()
            variants = self.by_char.get(other)
            if variants:
                extra = config.UPPER_FROM_LOWER_SCALE if ch.isupper() else config.LOWER_FROM_UPPER_SCALE
        if not variants:
            if ch not in self.warned:
                log.warning("No glyph for %r, using fallback font", ch)
                self.warned.add(ch)
            return self._font_glyph(ch), 1.0
        # Random variant, but not the same one as last time for this char.
        choices = [g for g in variants if g.variant != self.last_variant.get(ch)] or variants
        g = rng.choice(choices)
        self.last_variant[ch] = g.variant
        return g, extra


def _prepare(glyph: Glyph, scale: float, rng: random.Random, v: float,
             ink: tuple[int, int, int] | None, letter_gap: float) -> Placed:
    """Scale/rotate/recolour one glyph with jitter."""
    s = scale * (1 + rng.uniform(-1, 1) * config.SIZE_JITTER * v)
    w, h = max(1, round(glyph.image.width * s)), max(1, round(glyph.image.height * s))
    img = glyph.image.resize((w, h), Image.LANCZOS)
    baseline = glyph.baseline_offset * s
    if ink is not None:  # keep alpha, replace colour
        solid = Image.new("RGBA", img.size, (*ink, 0))
        solid.putalpha(img.getchannel("A"))
        img = solid
    angle = rng.uniform(-1, 1) * config.ROTATION_JITTER_DEG * v
    if abs(angle) > 0.05:
        img = img.rotate(angle, resample=Image.BICUBIC, expand=True)
        baseline += (img.height - h) / 2  # rotation around centre grows the image evenly
    return Placed(img, baseline, w + letter_gap)


def render_text(text: str, style: StyleProfile, options: RenderOptions | None = None,
                dpi: int = config.RENDER_DPI) -> list[Image.Image]:
    """Lay out `text` in the given handwriting style. Returns RGB page images."""
    o = options or RenderOptions()
    rng = random.Random(o.seed)
    v = o.variation
    mm = lambda x: mm_to_px(x, dpi)  # noqa: E731
    px300 = dpi / 300.0  # convert "300-DPI pixels" jitter values to page px

    target_xh = o.font_size * mm(o.line_spacing)
    scale = target_xh / max(style.avg_x_height, 1.0)
    rel = target_xh / mm(config.DEFAULT_FONT_SIZE * config.DEFAULT_LINE_SPACING_MM)  # spacing scales with size
    ink = _hex_to_rgb(o.ink_color) if o.ink_color else None
    src = GlyphSource(style)

    pages: list[Image.Image] = []
    page_w = round(mm(config.PAGE_SIZES_MM[o.page_size][0]))
    left, right = mm(o.margin_left), page_w - mm(o.margin_right)

    page = lines = None
    line_idx = 0
    x = left
    drift_phase = 0.0

    def new_page() -> None:
        nonlocal page, lines, line_idx
        if page is not None:
            pages.append(page)
        page, lines = make_paper(o.paper, o.page_size, dpi, o.line_spacing, o.margin_top)
        line_idx = 0

    def new_line() -> None:
        nonlocal line_idx, x, drift_phase
        line_idx += 1
        x = left
        drift_phase = rng.uniform(0, 2 * math.pi)
        if line_idx >= len(lines):
            new_page()

    def line_y(at_x: float) -> float:
        """Baseline y at a given x on the current line (with slow drift)."""
        amp = config.DRIFT_AMPLITUDE_PX * px300 * v
        return lines[line_idx] + amp * math.sin(2 * math.pi * at_x / mm(config.DRIFT_WAVELENGTH_MM) + drift_phase)

    def build_word(word: str) -> list[Placed]:
        out = []
        for ch in word:
            g, extra = src.get(ch, rng)
            gap = mm(config.LETTER_SPACING_MM + rng.uniform(-1, 1) * config.LETTER_SPACING_JITTER_MM * v) * rel
            out.append(_prepare(g, scale * extra, rng, v, ink, gap))
        return out

    new_page()
    drift_phase = rng.uniform(0, 2 * math.pi)
    text = text.replace("\r\n", "\n").replace("\t", "    ")

    for p_i, paragraph in enumerate(text.split("\n")):
        if p_i > 0:
            new_line()
        for word in paragraph.split(" "):
            if word == "":  # multiple spaces -> extra gap
                x += mm(config.WORD_SPACING_MM) * rel
                continue
            glyphs = build_word(word)
            width = sum(g.advance for g in glyphs)
            if x + width > right and x > left:
                new_line()
            opacity = 1 - rng.uniform(0, 1 - config.OPACITY_MIN) * v
            for g in glyphs:
                if x + g.image.width > right and x > left:  # word longer than a line
                    new_line()
                img = g.image
                if opacity < 0.999:
                    img = img.copy()
                    img.putalpha(img.getchannel("A").point(lambda a: int(a * opacity)))
                jitter = rng.uniform(-1, 1) * config.BASELINE_JITTER_PX * px300 * v
                top = line_y(x) - g.baseline + jitter
                page.alpha_composite(img, (int(round(x)), int(round(top))))
                x += g.advance
            gap = mm(config.WORD_SPACING_MM) * rel * (1 + rng.uniform(-1, 1) * config.WORD_SPACING_JITTER * v)
            x += gap

    pages.append(page)
    return [p.convert("RGB") for p in pages]


def save_png(pages: list[Image.Image], out_dir: Path, stem: str = "page") -> list[Path]:
    """Save each page as <stem>_<n>.png; returns the paths."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for i, p in enumerate(pages, 1):
        path = out_dir / f"{stem}_{i}.png"
        p.save(path)
        paths.append(path)
    return paths


def save_pdf(pages: list[Image.Image], path: Path, dpi: int = config.RENDER_DPI) -> Path:
    """Save all pages into one PDF at the right physical size."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    rgb = [p.convert("RGB") for p in pages]
    rgb[0].save(path, "PDF", save_all=True, append_images=rgb[1:], resolution=dpi)
    return path
