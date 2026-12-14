"""CLI: synthesize "phone photos" of a filled-in template, for testing.

Draws each character into its boxes with a handwriting-ish system font, then
rotates, perspective-warps, adds noise and changes brightness.

Usage (from backend/):  python scripts/make_fake_scan.py [--out DIR] [--seed N]
"""
import argparse
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import cv2  # noqa: E402
import numpy as np  # noqa: E402
from PIL import Image, ImageDraw, ImageFont  # noqa: E402

from app import config  # noqa: E402
from app.core.charset import (extra_page, get_extra_layout, get_layout, get_word_layout,  # noqa: E402
                              is_word_page, mm_to_px, num_pages, num_word_pages)
from app.core.template import render_template_page  # noqa: E402

PEN_RGB = (25, 40, 140)  # blue ballpoint
FONTS = ["segoepr.ttf", "comic.ttf", "arial.ttf"]


def _font(size: int) -> ImageFont.ImageFont:
    for f in FONTS:
        try:
            return ImageFont.truetype(f, size)
        except OSError:
            continue
    return ImageFont.load_default()


def fill_page(page: int, rng: random.Random, skip: set[str] = frozenset(),
              extra_words: list[str] | None = None) -> Image.Image:
    """Template page with characters (or whole words) written on the baseline of each box."""
    dpi = config.SCAN_DPI
    img = render_template_page(page, dpi, extra_words)
    d = ImageDraw.Draw(img)
    px = lambda v: mm_to_px(v, dpi)  # noqa: E731
    words = is_word_page(page)
    if page == extra_page():
        boxes = get_extra_layout(extra_words or [])[0]
    else:
        boxes = get_word_layout()[0] if words else get_layout()[0]
    for b in boxes:
        if b.page != page or b.char in skip:
            continue
        font = _font(int(px(5.5 if words else 8.5) * rng.uniform(0.92, 1.08)))
        x = px(b.x_mm + b.w_mm / 2) + rng.uniform(-8, 8)
        y = px(b.baseline_y_mm) + rng.uniform(-4, 4)
        d.text((x, y), b.char, fill=PEN_RGB, font=font, anchor="ms")  # middle-baseline
    return img


def photo_effects(img: Image.Image, rng: random.Random) -> np.ndarray:
    """Simulate a phone photo: background, rotation, perspective, light, noise."""
    a = cv2.cvtColor(np.array(img), cv2.COLOR_RGB2BGR)
    h, w = a.shape[:2]
    pad = 150
    canvas = np.full((h + 2 * pad, w + 2 * pad, 3), (70, 80, 95), np.uint8)  # dark desk
    canvas[pad:pad + h, pad:pad + w] = a
    H, W = canvas.shape[:2]

    # rotation
    M = cv2.getRotationMatrix2D((W / 2, H / 2), rng.uniform(-3, 3), 1.0)
    canvas = cv2.warpAffine(canvas, M, (W, H), borderValue=(70, 80, 95))
    # slight perspective
    j = lambda: rng.uniform(-40, 40)  # noqa: E731
    src = np.float32([[0, 0], [W, 0], [0, H], [W, H]])
    dst = np.float32([[j(), j()], [W + j(), j()], [j(), H + j()], [W + j(), H + j()]])
    canvas = cv2.warpPerspective(canvas, cv2.getPerspectiveTransform(src, dst), (W, H),
                                 borderValue=(70, 80, 95))
    # brightness gradient + noise + blur
    grad = np.linspace(rng.uniform(0.85, 0.95), rng.uniform(1.0, 1.05), W, dtype=np.float32)
    out = canvas.astype(np.float32) * grad[None, :, None] + rng.uniform(-15, 5)
    out += np.random.default_rng(rng.randint(0, 1 << 30)).normal(0, 5, out.shape)
    out = cv2.GaussianBlur(np.clip(out, 0, 255).astype(np.uint8), (3, 3), 0)
    return out


def make_fake_scans(out_dir: Path, seed: int = 42, skip: set[str] = frozenset(),
                    word_pages: bool = False, extra_words: list[str] | None = None) -> list[Path]:
    """Write one fake photo per template page (letters, the word sheet when
    `word_pages`, or only the assignment word page when `extra_words`);
    returns the file paths."""
    rng = random.Random(seed)
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    first = num_pages() if word_pages else 0
    count = num_word_pages() if word_pages else num_pages()
    if extra_words:
        first, count = extra_page(), 1
    for page in range(first, first + count):
        photo = photo_effects(fill_page(page, rng, skip, extra_words), rng)
        p = out_dir / f"fake_scan_page{page + 1}.png"
        cv2.imwrite(str(p), photo)
        paths.append(p)
    return paths


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=config.FAKE_SCANS_DIR)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    for p in make_fake_scans(args.out, args.seed):
        print(f"Fake scan written: {p}")


if __name__ == "__main__":
    main()
