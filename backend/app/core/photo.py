"""
"Phone photo" look: make a rendered page look like a photo of a notebook page.

A clean render is perfectly flat, evenly lit and perfectly straight, and that
is what makes it look printed. A page someone photographed with a phone has:
  1. the page lying on a desk, seen a little from the side (perspective),
  2. uneven light: brighter in the middle, a shadow towards one side,
  3. a colour cast from the room light (warm lamp or cool daylight),
  4. paper texture and camera noise, a slight blur, JPEG compression.
Every value is drawn from the page's own random generator, so each page of an
assignment looks like a separate photo.
"""
from __future__ import annotations

import random

import cv2
import numpy as np
from PIL import Image

from app import config


def as_phone_photo(page: Image.Image, rng: random.Random) -> Image.Image:
    """Return `page` (RGB) as if photographed on a desk with a phone."""
    a = np.asarray(page.convert("RGB")).astype(np.float32)
    h, w = a.shape[:2]
    nprng = np.random.default_rng(rng.randrange(2**32))

    # 4a. Paper texture: very soft blotches + fine grain, multiplied in.
    blot = cv2.resize(nprng.normal(0, 1, (h // 40 + 2, w // 40 + 2)).astype(np.float32), (w, h),
                      interpolation=cv2.INTER_CUBIC)
    a *= (1 + config.PHOTO_PAPER_TEXTURE * blot)[..., None]

    # 1. Put the page on a desk and look at it slightly from the side.
    m = config.PHOTO_DESK_MARGIN
    W, H = int(w * (1 + 2 * m)), int(h * (1 + 2 * m))
    desk = np.empty((H, W, 3), np.float32)
    desk[:] = rng.choice(config.PHOTO_DESK_COLOURS)
    j = config.PHOTO_PERSPECTIVE * w
    corners = np.float32([[0, 0], [w, 0], [w, h], [0, h]])
    target = np.float32([[w * m + rng.uniform(-j, j), h * m + rng.uniform(-j, j)],
                         [w * (1 + m) + rng.uniform(-j, j), h * m + rng.uniform(-j, j)],
                         [w * (1 + m) + rng.uniform(-j, j), h * (1 + m) + rng.uniform(-j, j)],
                         [w * m + rng.uniform(-j, j), h * (1 + m) + rng.uniform(-j, j)]])
    M = cv2.getPerspectiveTransform(corners, target)
    a = cv2.warpPerspective(a, M, (W, H), dst=desk, borderMode=cv2.BORDER_TRANSPARENT)

    # 2. Light: a soft vignette plus a shadow falling in from one side.
    ys, xs = np.mgrid[0:H, 0:W].astype(np.float32)
    cx, cy = W * rng.uniform(0.35, 0.65), H * rng.uniform(0.3, 0.6)
    r = np.sqrt(((xs - cx) / W) ** 2 + ((ys - cy) / H) ** 2)
    light = 1 - config.PHOTO_VIGNETTE * r ** 2
    side = rng.choice([xs / W, 1 - xs / W, ys / H])
    light *= 1 - config.PHOTO_SHADOW * rng.uniform(0.3, 1) * np.clip(side - 0.5, 0, None) * 2
    a *= light[..., None]

    # 3. Colour of the room light (warm lamp ... cool daylight), as (R, G, B) gains.
    warm = rng.uniform(-1, 1) * config.PHOTO_COLOUR_CAST
    a *= np.array([1 + warm, 1, 1 - warm], np.float32)

    # 4b. Camera: slight blur, sensor noise, then JPEG.
    a = cv2.GaussianBlur(a, (0, 0), config.PHOTO_BLUR_PX)
    a += nprng.normal(0, config.PHOTO_NOISE, a.shape).astype(np.float32)
    img = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8), "RGB")
    out = cv2.imencode(".jpg", np.asarray(img)[..., ::-1], [cv2.IMWRITE_JPEG_QUALITY, config.PHOTO_JPEG_QUALITY])[1]
    return Image.fromarray(cv2.imdecode(out, cv2.IMREAD_COLOR)[..., ::-1])
