"""
Habit learning: free handwriting pages -> numbers that describe HOW you write.

Unlike the template, these pages can contain anything (notes, diagrams,
headers). We don't try to read the words. We only measure geometry:

    x-height          typical height of small letters (the unit for everything else)
    slant             how much letters lean (deslanting search per word)
    word gap          space between words on a line
    letter gap        space between separate pieces inside a word
    size variation    how much word size changes
    baseline wobble   how far words sit above/below the line they belong to
    line tilt         how much whole lines tilt up/down
    cross-out rate    how often a word is scribbled out
    ink colour        median colour of your pen

Pipeline per page:
  1. ink mask (coloured-pen mode drops black printed text and grey shadows)
  2. join letters into word blobs with a horizontal dilation
  3. group words into lines
  4. measure each word, then take robust medians over all pages
"""
from __future__ import annotations

import logging
import math
from dataclasses import dataclass, field

import cv2
import numpy as np

from app import config

log = logging.getLogger(__name__)

# Allowed range for every learned habit. Keeps one bad page from producing
# absurd numbers (e.g. a slant of 40 degrees).
HABIT_LIMITS: dict[str, tuple[float, float]] = {
    "slant_deg": (-25.0, 25.0),
    "word_gap_ratio": (0.4, 2.5),
    "letter_gap_ratio": (0.0, 0.5),
    "size_variation": (0.0, 0.15),
    "baseline_wobble": (0.0, 0.35),
    "line_tilt_deg": (0.0, 3.0),
    "crossout_rate": (0.0, 0.15),
}


@dataclass
class Word:
    """One word blob found on a page (page pixel coordinates)."""
    x: int
    y: int
    w: int
    h: int
    x_height: float   # height of the dense middle band
    baseline: float   # y of the bottom of that band
    density: float    # ink pixels / box area
    mask: np.ndarray  # binary crop of the word
    crossed: bool = False  # set by learn_habits()


@dataclass
class HabitReport:
    """Result of learning: the habits plus some numbers for the UI."""
    habits: dict[str, float]
    ink_rgb: tuple[int, int, int]
    x_height_px: float
    pages: int
    words: int
    lines: int
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {"habits": self.habits, "ink_rgb": list(self.ink_rgb), "x_height_px": round(self.x_height_px, 1),
                "pages": self.pages, "words": self.words, "lines": self.lines, "notes": self.notes}


# ---------------------------------------------------------------------------
# Step 1: ink mask
# ---------------------------------------------------------------------------
def ink_mask(img: np.ndarray) -> tuple[np.ndarray, bool]:
    """Return (binary ink mask 0/1, used_colour_mode).

    Dark pixels are found with an adaptive threshold (robust to shadows).
    If most of them are coloured (a blue/red pen), only coloured pixels are
    kept, which removes printed black text, spiral binding and grey shadows.
    """
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    block = max(15, int(img.shape[1] * config.DARK_INK_BLOCK_FRAC) | 1)  # must be odd
    dark = cv2.adaptiveThreshold(gray, 1, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV,
                                 block, config.DARK_INK_C)
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    # Coloured ink: saturated AND not too dark (very dark pixels have
    # meaningless hue/saturation, e.g. black print with a colour cast).
    colored = dark & ((hsv[..., 1] > config.INK_SATURATION_MIN)
                      & (hsv[..., 2] > config.INK_VALUE_MIN)).astype(np.uint8)
    use_colour = colored.sum() > config.COLORED_INK_MIN_FRACTION * max(dark.sum(), 1)
    if use_colour:
        # Keep only pixels close to the pen's own hue: drops printed logos in
        # other colours. (OpenCV hue runs 0..179 and wraps around.)
        hue = hsv[..., 0].astype(np.int16)
        pen_hue = int(np.median(hue[colored.astype(bool)]))
        diff = np.abs(hue - pen_hue)
        diff = np.minimum(diff, 180 - diff)
        mask = colored & (diff <= config.INK_HUE_TOLERANCE).astype(np.uint8)
    else:
        mask = dark
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))
    # Ignore a thin frame around the page (photo edges, binder holes).
    m = int(min(mask.shape) * config.PAGE_EDGE_IGNORE_FRAC)
    mask[:m], mask[-m:], mask[:, :m], mask[:, -m:] = 0, 0, 0, 0
    return mask, bool(use_colour)


def is_crossed_out(word: "Word", med_density: float, med_xh: float) -> bool:
    """Decide if a word was crossed out.

    Two signs, both measured relative to this writer's normal words:
      * scribbled over: much denser than usual AND the dense middle band is
        much taller than a normal x-height (the scribble fills it)
      * struck through: a long horizontal stroke runs through the middle band
        (only checked for longer words; single characters like "+" or "7"
        naturally contain horizontal strokes)
    Underlines are ignored because they sit below the middle band.
    """
    if (word.density > config.CROSSOUT_REL_DENSITY * med_density
            and word.x_height > config.CROSSOUT_REL_BAND * med_xh):
        return True
    if word.w < config.STRIKE_MIN_WORD_XH * med_xh:
        return False
    k = max(5, int(med_xh * config.STRIKE_MIN_LEN_XH))
    # Thicken vertically first so a slightly wavy hand-drawn line still
    # survives an opening with a long horizontal kernel.
    thick = cv2.dilate(word.mask, np.ones((config.STRIKE_WAVE_TOLERANCE_PX, 1), np.uint8))
    horiz = cv2.morphologyEx(thick, cv2.MORPH_OPEN, np.ones((1, k), np.uint8))
    top = int(word.baseline - word.y - word.x_height)
    band = horiz[max(top, 0):int(word.baseline - word.y)]
    if band.size == 0:
        return False
    run = band.any(axis=0).sum()  # columns covered by a long horizontal stroke
    return run > config.STRIKE_MIN_COVER * word.w


# ---------------------------------------------------------------------------
# Step 2 + 3: words and lines
# ---------------------------------------------------------------------------
def _core_band(word_mask: np.ndarray) -> tuple[float, float]:
    """Height and bottom of the dense middle band of a word (x-height zone).

    Rows with at least half the peak ink count belong to the band.
    """
    rows = word_mask.sum(axis=1).astype(np.float32)
    if rows.max() == 0:
        return 0.0, 0.0
    dense = np.nonzero(rows >= 0.5 * rows.max())[0]
    return float(dense[-1] - dense[0] + 1), float(dense[-1])


def find_words(mask: np.ndarray) -> tuple[list[Word], float]:
    """Find word blobs on one page. Returns (words, typical letter height)."""
    H, W = mask.shape
    n, _, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    heights = stats[1:, cv2.CC_STAT_HEIGHT]
    areas = stats[1:, cv2.CC_STAT_AREA]
    heights = heights[areas > 20]
    if len(heights) == 0:
        return [], 0.0
    letter_h = float(np.median(heights))

    # Glue letters of a word together, but not neighbouring words.
    kw, kh = max(3, int(letter_h * 0.45)), max(1, int(letter_h * 0.15))
    joined = cv2.dilate(mask, np.ones((kh, kw), np.uint8))
    n, labels, stats, _ = cv2.connectedComponentsWithStats(joined, connectivity=8)

    words = []
    for i in range(1, n):
        x, y, w, h, _ = stats[i]
        ink = mask[y:y + h, x:x + w] * (labels[y:y + h, x:x + w] == i)
        ink_px = int(ink.sum())
        if ink_px < config.MIN_WORD_AREA_FRAC * H * W:
            continue
        if h > config.MAX_WORD_HEIGHT_FRAC * H or w > 0.9 * W:  # boxes, diagrams, rules
            continue
        xh, base = _core_band(ink)
        if xh < 3:
            continue
        words.append(Word(int(x), int(y), int(w), int(h), xh, y + base, ink_px / (w * h), ink.astype(np.uint8)))
    return words, letter_h


def group_lines(words: list[Word], x_height: float) -> list[list[Word]]:
    """Group words into text lines by their baseline height."""
    lines: list[list[Word]] = []
    for wd in sorted(words, key=lambda w: w.baseline):
        if lines and abs(np.median([w.baseline for w in lines[-1]]) - wd.baseline) < 0.8 * x_height:
            lines[-1].append(wd)
        else:
            lines.append([wd])
    return [sorted(line, key=lambda w: w.x) for line in lines]


# ---------------------------------------------------------------------------
# Step 4: measurements
# ---------------------------------------------------------------------------
def word_slant(word_mask: np.ndarray) -> float | None:
    """Estimate slant (degrees, + = leaning right) of one word.

    Classic deslanting: shear the word by different angles; the angle that
    makes vertical strokes most upright gives the "peakiest" column profile,
    i.e. the largest sum of squared column counts.
    """
    h, w = word_mask.shape
    if w < 2 * h or h < 8:
        return None
    pad = int(h * math.tan(math.radians(config.SLANT_SEARCH_DEG))) + 2
    src = cv2.copyMakeBorder(word_mask.astype(np.float32), 0, 0, pad, pad, cv2.BORDER_CONSTANT)
    best, best_score = 0.0, -1.0
    for deg in range(-config.SLANT_SEARCH_DEG, config.SLANT_SEARCH_DEG + 1, 2):
        k = math.tan(math.radians(deg))
        M = np.float32([[1, k, -k * h], [0, 1, 0]])  # x' = x - k*(h - y): undoes a lean of `deg`
        sheared = cv2.warpAffine(src, M, (src.shape[1], h))
        score = float((sheared.sum(axis=0) ** 2).sum())
        if score > best_score:
            best, best_score = float(deg), score
    return best


def letter_gaps(word_mask: np.ndarray) -> list[float]:
    """Horizontal gaps between separate ink pieces inside one word (px)."""
    n, _, stats, _ = cv2.connectedComponentsWithStats(word_mask, connectivity=8)
    boxes = sorted((s[0], s[0] + s[2]) for s in stats[1:] if s[4] > 15)
    gaps, right = [], None
    for x0, x1 in boxes:
        if right is not None and x0 > right:
            gaps.append(float(x0 - right))
        right = x1 if right is None else max(right, x1)
    return gaps


def _clamp(name: str, value: float) -> float:
    lo, hi = HABIT_LIMITS[name]
    return float(min(max(value, lo), hi))


def learn_habits(pages: list[np.ndarray]) -> tuple[HabitReport, list[np.ndarray]]:
    """Measure handwriting habits over all pages.

    Returns the report and one debug image per page (word boxes drawn;
    red = counted as crossed out).
    """
    all_words: list[Word] = []
    all_lines: list[list[Word]] = []
    ink_pixels: list[np.ndarray] = []
    debug: list[np.ndarray] = []
    notes: list[str] = []

    for idx, img in enumerate(pages):
        mask, colour_mode = ink_mask(img)
        words, _ = find_words(mask)
        if not words:
            notes.append(f"Page {idx + 1}: no handwriting found.")
            debug.append(img.copy())
            continue
        xh = float(np.median([w.x_height for w in words]))
        dens = float(np.median([w.density for w in words]))
        for w in words:
            w.crossed = is_crossed_out(w, dens, xh)
        lines = group_lines(words, xh)
        all_words += words
        all_lines += lines
        ink_pixels.append(img[mask.astype(bool)])
        if not colour_mode:
            notes.append(f"Page {idx + 1}: pen looks black/grey, printed text may be counted as handwriting.")

        dbg = img.copy()
        for line in lines:
            for w in line:
                crossed = w.crossed
                cv2.rectangle(dbg, (w.x, w.y), (w.x + w.w, w.y + w.h), (0, 0, 255) if crossed else (0, 170, 0), 2)
                cv2.line(dbg, (w.x, int(w.baseline)), (w.x + w.w, int(w.baseline)), (255, 120, 0), 1)
        debug.append(dbg)

    if len(all_words) < config.MIN_WORDS_FOR_STATS:
        notes.append(f"Only {len(all_words)} words found; using default habits.")
        return HabitReport(dict(config.DEFAULT_HABITS), config.DEFAULT_INK_RGB, 0.0, len(pages),
                           len(all_words), len(all_lines), notes), debug

    # x-height is measured per page because pages may be photographed at
    # different zoom levels; every ratio below uses the word's own x-height.
    x_height = float(np.median([w.x_height for w in all_words]))
    h = dict(config.DEFAULT_HABITS)

    slants = [s for w in all_words if not w.crossed and (s := word_slant(w.mask)) is not None]
    if slants:
        h["slant_deg"] = _clamp("slant_deg", float(np.median(slants)))

    word_gaps, tilt, wobble = [], [], []
    for line in all_lines:
        lx = float(np.median([w.x_height for w in line]))
        for a, b in zip(line, line[1:]):
            gap = b.x - (a.x + a.w)
            if 0 < gap < 6 * lx:
                word_gaps.append(gap / lx)
        if len(line) >= 3:
            xs = np.array([w.x + w.w / 2 for w in line])
            ys = np.array([w.baseline for w in line])
            slope, icpt = np.polyfit(xs, ys, 1)
            tilt.append(math.degrees(math.atan(slope)))
            wobble.append(float(np.std(ys - (slope * xs + icpt))) / lx)
    if word_gaps:
        h["word_gap_ratio"] = _clamp("word_gap_ratio", float(np.median(word_gaps)))
    if tilt:
        h["line_tilt_deg"] = _clamp("line_tilt_deg", float(np.std(tilt)))
    if wobble:
        h["baseline_wobble"] = _clamp("baseline_wobble", float(np.median(wobble)))

    lg = [g / w.x_height for w in all_words for g in letter_gaps(w.mask) if g < 1.5 * w.x_height]
    if len(lg) >= 5:
        h["letter_gap_ratio"] = _clamp("letter_gap_ratio", float(np.median(lg)))

    # Robust spread (IQR / 1.35 ~ std for normal data), so brackets and digits
    # mixed in with words don't inflate it.
    sizes = np.array([w.x_height for w in all_words])
    q1, q3 = np.percentile(sizes, [25, 75])
    h["size_variation"] = _clamp("size_variation", float((q3 - q1) / 1.35 / np.median(sizes)))
    crossed = sum(w.crossed for w in all_words)
    h["crossout_rate"] = _clamp("crossout_rate", crossed / len(all_words))

    ink = np.concatenate(ink_pixels) if ink_pixels else np.empty((0, 3))
    b, g, r = (int(np.median(ink[:, i])) for i in range(3)) if len(ink) else config.DEFAULT_INK_RGB[::-1]
    report = HabitReport({k: round(v, 3) for k, v in h.items()}, (r, g, b), x_height, len(pages),
                         len(all_words), len(all_lines), notes)
    log.info("Learned habits from %d words / %d lines: %s", len(all_words), len(all_lines), report.habits)
    return report, debug
