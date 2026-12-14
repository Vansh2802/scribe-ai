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

import cv2
import numpy as np
from PIL import Image, ImageFont

from app import config
from app.core import joins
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
    dx: float = 0.0   # paste offset so a slanted glyph keeps its foot in place
    char: str = ""    # which character this is (joined writing needs it)


def _hex_to_rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def _style_ink_rgb(style: StyleProfile) -> tuple[int, int, int]:
    """Typical pen colour of the style (used for fallback characters).

    From the template letters if there are any, else the colour learned from
    the user's notes, else a default blue.
    """
    if not style.glyphs and style.habit_report and style.habit_report.get("ink_rgb"):
        return tuple(int(c) for c in style.habit_report["ink_rgb"])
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

    def __init__(self, style: StyleProfile, generator=None) -> None:
        self.by_char = style.by_char()
        self.glyphs_list = style.glyphs
        # With no letters yet (style learned from pages only) every character
        # comes from the fallback font, drawn at a fixed reference size.
        self.x_height = style.avg_x_height if style.glyphs else config.NO_GLYPH_X_HEIGHT
        self.generator = generator
        self.ink = _style_ink_rgb(style)
        self.last_variant: dict[str, int] = {}
        self._font_cache: dict[str, Glyph] = {}
        self.warned: set[str] = set()
        self._pen: float | None = None

    @property
    def pen_width(self) -> float:
        """Stroke width of the user's letters (glyph px), measured once."""
        if self._pen is None:
            self._pen = joins.pen_width(self.glyphs_list) if self.glyphs_list else config.JOIN_DEFAULT_PEN_PX
        return self._pen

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
        # Sometimes use a brand-new variant drawn by the AI model.
        if self.generator is not None and self.generator.has(ch) and rng.random() < config.GLYPH_AI_MIX:
            g = self.generator.sample(ch, rng)
            if g is not None:
                return g, extra
        # Random variant, but not the same one as last time for this char.
        choices = [g for g in variants if g.variant != self.last_variant.get(ch)] or variants
        g = rng.choice(choices)
        self.last_variant[ch] = g.variant
        return g, extra


def _hand_variation(img: Image.Image, rng: random.Random, v: float) -> Image.Image:
    """Make this copy of a letter slightly different from every other copy.

    1. A smooth random bend: a few random shifts on a coarse grid, blown up to
       the image size (so neighbouring pixels move together), then applied
       with cv2.remap.
    2. Pen pressure: the whole letter a little lighter or darker.
    """
    a = np.asarray(img).astype(np.float32)
    h, w = a.shape[:2]
    amp = config.WARP_AMPLITUDE * h * v
    if amp >= 0.3 and h > 4 and w > 4:
        nprng = np.random.default_rng(rng.randrange(2**32))
        g = config.WARP_GRID
        dx = cv2.resize(nprng.uniform(-amp, amp, (g, g)).astype(np.float32), (w, h), interpolation=cv2.INTER_CUBIC)
        dy = cv2.resize(nprng.uniform(-amp, amp, (g, g)).astype(np.float32), (w, h), interpolation=cv2.INTER_CUBIC)
        xs, ys = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
        a = cv2.remap(a, xs + dx, ys + dy, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
    a[..., 3] *= rng.uniform(1 - (1 - config.INK_PRESSURE_MIN) * v, 1.0)
    return Image.fromarray(np.clip(a, 0, 255).astype(np.uint8), "RGBA")


def _prepare(glyph: Glyph, scale: float, rng: random.Random, v: float,
             ink: tuple[int, int, int] | None, letter_gap: float, slant_deg: float = 0.0) -> Placed:
    """Scale/slant/rotate/recolour one glyph with jitter.

    Returns the image, where its baseline is, and a paste offset (dx) that
    keeps the letter's foot in the same place after slanting/rotating.
    """
    s = scale * (1 + rng.uniform(-1, 1) * config.SIZE_JITTER * v)
    sx = s * (1 + rng.uniform(-1, 1) * config.WIDTH_JITTER * v)  # a bit narrower or wider
    w, h = max(1, round(glyph.image.width * sx)), max(1, round(glyph.image.height * s))
    img = _hand_variation(glyph.image.resize((w, h), Image.LANCZOS), rng, v)
    baseline = glyph.baseline_offset * s
    if ink is not None:  # keep alpha, replace colour
        solid = Image.new("RGBA", img.size, (*ink, 0))
        solid.putalpha(img.getchannel("A"))
        img = solid
    dx = 0.0
    if abs(slant_deg) > 0.2:
        # Shear the glyph. For every output pixel PIL looks up the input pixel
        #     x_in = x_out - k*(h - y) - shift
        # so the top leans right when k > 0. `shift` keeps everything inside
        # the image when k < 0 (leaning left).
        k = math.tan(math.radians(slant_deg))
        shift = 0.0 if k > 0 else -k * h
        img = img.transform((int(w + abs(k) * h) + 1, h), Image.AFFINE,
                            (1, k, -k * h - shift, 0, 1, 0), resample=Image.BICUBIC)
        # The point on the baseline moved right by k*(h - baseline) + shift:
        # paste the image that much further left so the letter's foot stays put.
        dx = -(k * (h - baseline) + shift)
    angle = rng.uniform(-1, 1) * config.ROTATION_JITTER_DEG * v
    if abs(angle) > 0.05:
        before_w, before_h = img.size
        img = img.rotate(angle, resample=Image.BICUBIC, expand=True)
        baseline += (img.height - before_h) / 2  # rotation around centre grows the image evenly
        dx -= (img.width - before_w) / 2
    return Placed(img, baseline, w + letter_gap, dx, glyph.char)


# Cache of loaded AI models: (path, file mtime) -> GlyphGenerator
_GENERATORS: dict[tuple[str, float], object] = {}


def _load_generator(style: StyleProfile):
    """Return the style's trained AI glyph model, or None if there isn't one."""
    from app.core import glyph_model, style_store

    if not style.style_id or not glyph_model.torch_available():
        return None
    path = style_store.model_path(style.style_id)
    if not path.exists():
        return None
    key = (str(path), path.stat().st_mtime)
    if key not in _GENERATORS:
        _GENERATORS.clear()  # keep only the latest model in memory
        _GENERATORS[key] = glyph_model.GlyphGenerator(path, _style_ink_rgb(style))
    return _GENERATORS[key]


def _template_slant(style: StyleProfile) -> float:
    """Slant already present in the template letters (degrees).

    The template letters are pasted side by side on their baseline into one
    strip and measured like a word. Learned page slant is applied only as
    the DIFFERENCE, so letters that already lean are not leaned twice.
    """
    from app.core.learn import word_slant

    letters = [g for g in style.glyphs if g.char in "abcdefghijklmnopqrstuvwxyz" and g.variant == 0]
    if len(letters) < 5:
        return 0.0
    top = max(g.baseline_offset for g in letters)
    bottom = max(g.image.height - g.baseline_offset for g in letters)
    strip = np.zeros((top + bottom, sum(g.image.width for g in letters)), np.uint8)
    x = 0
    for g in letters:
        a = np.asarray(g.image.getchannel("A")) > 100
        y = top - g.baseline_offset
        strip[y:y + a.shape[0], x:x + a.shape[1]] |= a
        x += a.shape[1]
    return word_slant(strip) or 0.0


def _make_typo(word: str, rng: random.Random) -> str:
    """A believable slip of the pen: swap, drop or double one letter."""
    if len(word) < 3:
        return word + word[-1]
    i = rng.randrange(1, len(word) - 1)
    kind = rng.choice(["swap", "drop", "double"])
    if kind == "swap":
        return word[:i] + word[i + 1] + word[i] + word[i + 2:]
    if kind == "drop":
        return word[:i] + word[i + 1:]
    return word[:i] + word[i] + word[i:]


def _strike(page: Image.Image, x0: float, x1: float, y_mid: float, height: float,
            colour: tuple[int, int, int], rng: random.Random, width: int) -> None:
    """Scribble a few wavy lines over a word, like crossing it out by hand."""
    from PIL import ImageDraw

    d = ImageDraw.Draw(page)
    for _ in range(config.STRIKE_LINES):
        y = y_mid + rng.uniform(-0.25, 0.25) * height
        pts, steps = [], 8
        for i in range(steps + 1):
            px = x0 + (x1 - x0) * i / steps
            pts.append((px, y + rng.uniform(-0.12, 0.12) * height))
        d.line(pts, fill=(*colour, 255), width=width, joint="curve")


def _bank_word(bank: dict[str, list[Glyph]] | None, word: str, rng: random.Random) -> Glyph | None:
    """A real copy of `word` from the user's notes, or None.

    The capital letter must match too ("The" is not "the"), and words in
    capitals or with digits are always built letter by letter."""
    if not bank or not word.isalpha() or (len(word) > 1 and word.isupper()):
        return None
    copies = [g for g in bank.get(word.lower(), []) if g.char[:1].isupper() == word[:1].isupper()]
    return rng.choice(copies) if copies else None


def render_text(text: str, style: StyleProfile, options: RenderOptions | None = None,
                dpi: int = config.RENDER_DPI) -> list[Image.Image]:
    """Lay out `text` in the given handwriting style. Returns RGB page images.

    Two layers of "you":
      * letter SHAPES come from the template glyphs (+ AI-generated variants)
      * HABITS (spacing, slant, size changes, wobble, crossed-out words) come
        from the free handwriting pages, if the style has learned them.
      * WORDS from the word sheet: a word the user wrote there is pasted in
        whole, exactly as they wrote it, instead of being built letter by letter.
    """
    o = options or RenderOptions()
    rng = random.Random(o.seed)
    v = o.variation
    mm = lambda x: mm_to_px(x, dpi)  # noqa: E731
    px300 = dpi / 300.0  # convert "300-DPI pixels" jitter values to page px

    learned = o.use_habits and bool(style.habits)
    habits = {**config.DEFAULT_HABITS, **(style.habits or {})} if learned else dict(config.DEFAULT_HABITS)
    generator = _load_generator(style) if o.ai_letters else None
    src = GlyphSource(style, generator)
    word_bank = style.word_bank() if o.real_words else {}

    # Text size: chosen by the user, or how big YOU write between ruled lines.
    font_size = o.font_size if o.font_size is not None else habits["size_on_rule"]
    target_xh = font_size * mm(o.line_spacing)
    scale = target_xh / max(src.x_height, 1.0)
    # Real x-height of the placed letters: a glyph's baseline_offset includes
    # the small padding kept above it. Whole words are sized to match this.
    letter_xh = (src.x_height - config.GLYPH_PAD_PX) * scale if style.glyphs else target_xh
    rel = target_xh / mm(config.DEFAULT_FONT_SIZE * config.DEFAULT_LINE_SPACING_MM)  # spacing scales with size
    ink = _hex_to_rgb(o.ink_color) if o.ink_color else None
    strike_colour = ink or src.ink

    if learned:
        # Spacing in units of YOUR x-height, measured from your pages.
        # Glyph images carry a little transparent padding on both sides; take
        # it off so the visible gap between letters matches the learned one.
        letter_gap_px = habits["letter_gap_ratio"] * target_xh - 2 * config.GLYPH_PAD_PX * scale
        word_gap_px = habits["word_gap_ratio"] * target_xh
        slant = habits["slant_deg"] - (_template_slant(style) if style.glyphs else 0.0)
        slant = max(-config.MAX_EXTRA_SLANT_DEG, min(config.MAX_EXTRA_SLANT_DEG, slant))
    else:
        letter_gap_px = mm(config.LETTER_SPACING_MM) * rel
        word_gap_px = mm(config.WORD_SPACING_MM) * rel
        slant = 0.0
    mistake_rate = min(habits["crossout_rate"], config.MISTAKE_RATE_CAP) if (o.mistakes and learned) else 0.0

    pages: list[Image.Image] = []
    page_w = round(mm(config.PAGE_SIZES_MM[o.page_size][0]))
    left, right = mm(o.margin_left), page_w - mm(o.margin_right)

    page = lines = None
    line_idx = 0
    x = left
    drift_phase = 0.0
    line_tilt = 0.0  # tangent of this line's tilt

    def new_page() -> None:
        nonlocal page, lines, line_idx
        if page is not None:
            pages.append(page)
        page, lines = make_paper(o.paper, o.page_size, dpi, o.line_spacing, o.margin_top)
        line_idx = 0

    def start_line() -> None:
        nonlocal drift_phase, line_tilt
        drift_phase = rng.uniform(0, 2 * math.pi)
        line_tilt = math.tan(math.radians(rng.gauss(0, habits["line_tilt_deg"]) * v)) if learned else 0.0

    def new_line() -> None:
        nonlocal line_idx, x
        line_idx += 1
        x = left
        start_line()
        if line_idx >= len(lines):
            new_page()

    def line_y(at_x: float) -> float:
        """Baseline y at a given x on the current line (slow drift + tilt)."""
        amp = config.DRIFT_AMPLITUDE_PX * px300 * v
        wave = amp * math.sin(2 * math.pi * at_x / mm(config.DRIFT_WAVELENGTH_MM) + drift_phase)
        # People follow the ruled lines: drift, but never into the next line.
        limit = config.MAX_LINE_DRIFT * mm(o.line_spacing)
        offset = max(-limit, min(limit, wave + line_tilt * (at_x - left)))
        return lines[line_idx] + offset

    def build_word(word: str) -> list[Placed]:
        # One size factor per word: some words come out a bit bigger/smaller.
        size = max(0.7, 1 + rng.gauss(0, habits["size_variation"]) * v) if learned else 1.0
        word_scale = scale * size
        core = word.strip(config.WORD_BANK_STRIP)
        real = _bank_word(word_bank, core, rng) if core else None
        if real is not None:  # the user wrote this very word in their notes
            head, tail = word.split(core, 1)
            bank_scale = letter_xh / config.WORD_BANK_X_HEIGHT * size
            placed = _prepare(real, bank_scale, rng, v, ink or src.ink, letter_gap_px)  # already slanted by hand
            placed.char = ""  # never joined to its neighbours
            return build_word(head) + [placed] + build_word(tail) if (head or tail) else [placed]
        out = []
        for i, ch in enumerate(word):
            g, extra = src.get(ch, rng)
            gap = letter_gap_px + mm(rng.uniform(-1, 1) * config.LETTER_SPACING_JITTER_MM * v) * rel
            if o.joined and i + 1 < len(word) and joins.can_join(ch, word[i + 1]):
                gap += config.JOIN_EXTRA_GAP_XH * target_xh  # room for the connecting stroke
            placed = _prepare(g, word_scale * extra, rng, v, ink, gap, slant)
            placed.char = ch  # the glyph may be a fallback for another case
            out.append(placed)
        return out

    def place_word(glyphs: list[Placed]) -> tuple[float, float]:
        """Draw a built word at x on the current line. Returns (x_start, x_end)."""
        nonlocal x
        width = sum(g.advance for g in glyphs)
        if x + width > right and x > left:
            new_line()
        opacity = 1 - rng.uniform(0, 1 - config.OPACITY_MIN) * v
        wobble = rng.gauss(0, habits["baseline_wobble"]) * target_xh * v if learned else 0.0
        x_start = x
        prev: tuple[str, tuple[float, float] | None, int] | None = None  # (char, exit point, line)
        too_long = width > right - left  # only then may a word be split over two lines
        for g in glyphs:
            if too_long and x + g.image.width > right and x > left:
                new_line()
            img = g.image
            if opacity < 0.999:
                img = img.copy()
                img.putalpha(img.getchannel("A").point(lambda a: int(a * opacity)))
            jitter = rng.uniform(-1, 1) * config.BASELINE_JITTER_PX * px300 * v
            top = line_y(x) - g.baseline + jitter + wobble
            pos = (int(round(x + g.dx)), int(round(top)))
            page.alpha_composite(img, pos)
            if o.joined:
                prev = join_to_previous(g, pos, prev, opacity) if g.char else None
            x += g.advance
        return x_start, x

    def join_to_previous(g: Placed, pos: tuple[int, int], prev, opacity: float):
        """Joined writing: connect this letter to the one before it. Returns this letter's join info."""
        xh = target_xh  # x-height on the page
        entry, exit_ = joins.anchors(g.image, g.baseline, xh, g.char, prev[0] if prev else "")
        if prev and prev[1] and entry and prev[2] == line_idx and joins.can_join(prev[0], g.char):
            start = prev[1]
            end = (entry[0] + pos[0], entry[1] + pos[1])
            pen = src.pen_width * scale
            joins.draw_connector(page, start, end, pen, xh, strike_colour, opacity)
        out = (exit_[0] + pos[0], exit_[1] + pos[1]) if exit_ else None
        return g.char, out, line_idx

    def word_gap() -> float:
        return word_gap_px * (1 + rng.uniform(-1, 1) * config.WORD_SPACING_JITTER * v)

    new_page()
    start_line()
    text = text.replace("\r\n", "\n").replace("\t", "    ")

    # Your habit of leaving an empty line between points (learned from your notes).
    blank_between = learned and habits["blank_line_rate"] >= config.BLANK_LINE_HABIT_MIN
    paragraphs = text.split("\n")
    for p_i, paragraph in enumerate(paragraphs):
        if p_i > 0:
            new_line()
            if blank_between and paragraph.strip() and paragraphs[p_i - 1].strip() and line_idx > 0:
                new_line()
        for word in paragraph.split(" "):
            if word == "":  # multiple spaces -> extra gap
                x += word_gap_px
                continue
            # A slip of the pen: write a wrong version, cross it out, carry on.
            if mistake_rate and len(word) >= 3 and word.isalpha() and rng.random() < mistake_rate:
                typo = place_word(build_word(_make_typo(word, rng)))
                y_mid = line_y(typo[0]) - target_xh / 2
                # Crossed out with the same pen: at least as thick as the letters' strokes.
                pen = max(src.pen_width * scale, target_xh * config.STRIKE_WIDTH_XH)
                _strike(page, typo[0] - 2, typo[1], y_mid, target_xh, strike_colour, rng, max(2, round(pen)))
                x += word_gap()
            place_word(build_word(word))
            x += word_gap()

    pages.append(page)
    pages = [p.convert("RGB") for p in pages]
    if o.look == "photo":  # each page looks like its own phone photo
        from app.core.photo import as_phone_photo
        pages = [as_phone_photo(p, rng) for p in pages]
    return pages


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
