"""Things that make the output look like a real person's page."""
import random

import cv2
import numpy as np
from PIL import Image

from app import config
from app.core.learn import learn_habits, rule_gap
from app.core.photo import as_phone_photo
from app.core.render import _prepare, render_text
from app.core.segment import process_scan
from app.core.style_store import StyleProfile
from app.models.schemas import RenderOptions


def test_template_photographed_under_a_warm_lamp_keeps_the_blue_pen(fake_scans, tmp_path):
    warm = []
    for i, p in enumerate(fake_scans):
        img = cv2.imread(str(p)).astype(np.float32)
        h, w = img.shape[:2]
        shade = np.linspace(1.0, 0.65, w)[None, :, None]  # shadow towards the right
        img = img * shade * np.array([0.72, 0.86, 1.0])     # warm light (BGR)
        out = tmp_path / f"warm_{i}.jpg"
        cv2.imwrite(str(out), np.clip(img, 0, 255).astype(np.uint8), [cv2.IMWRITE_JPEG_QUALITY, 60])
        warm.append(out)
    style = process_scan(warm, "warm")
    assert len(style.glyphs) == 231
    r, g, b = np.asarray(style.glyphs[0].image)[..., :3].reshape(-1, 3)[0]
    assert b > r + 50  # blue, not the purple-grey the lamp makes it look


def _ruled_page(gap: int = 40, n: int = 20) -> np.ndarray:
    page = np.full((gap * (n + 2), 800, 3), 245, np.uint8)
    for i in range(1, n + 1):
        cv2.line(page, (0, i * gap), (799, i * gap), (215, 200, 185), 1)  # faint blue rule
    return page


def test_rule_gap_is_measured():
    assert abs(rule_gap(_ruled_page(gap=40)) - 40) <= 1
    assert rule_gap(np.full((600, 800, 3), 245, np.uint8)) is None  # plain paper


def test_learner_sees_size_on_rule_and_empty_lines(style):
    """Write on every other rule of a ruled page and check both habits."""
    page = _ruled_page(gap=40, n=30)
    rng = random.Random(1)
    words = [g for g in style.glyphs if g.char in "mnaeou" and g.variant == 0]
    for line in range(2, 30, 2):  # always skip a rule
        x = 40
        for _ in range(5):
            for _ in range(4):
                g = rng.choice(words)
                a = np.asarray(g.image.resize((g.image.width // 2, g.image.height // 2)))
                top = line * 40 - g.baseline_offset // 2
                hh, ww = a.shape[:2]
                region = page[top:top + hh, x:x + ww].astype(np.float32)
                alpha = a[..., 3:4] / 255.0
                page[top:top + hh, x:x + ww] = (region * (1 - alpha) + np.array([140, 48, 28]) * alpha).astype(np.uint8)
                x += ww
            x += 25
    report, _ = learn_habits([page])
    assert report.habits["blank_line_rate"] >= config.BLANK_LINE_HABIT_MIN
    assert 0.2 <= report.habits["size_on_rule"] <= 0.6


def _lines_used(style, habits) -> int:
    s = StyleProfile(name="t", glyphs=style.glyphs, style_id="", habits={**config.DEFAULT_HABITS, **habits})
    img = render_text("one\ntwo\nthree\nfour", s, RenderOptions(seed=1, paper="plain", variation=0), dpi=60)[0]
    rows = (np.asarray(img.convert("L")) < 150).any(axis=1)
    return int(np.nonzero(rows)[0].max() - np.nonzero(rows)[0].min())


def test_empty_line_between_points_when_that_is_your_habit(style):
    assert _lines_used(style, {"blank_line_rate": 0.4}) > 1.5 * _lines_used(style, {"blank_line_rate": 0.0})


def test_text_size_follows_your_notes_unless_you_choose_one(style):
    def ink_height(habits, font_size=None):
        s = StyleProfile(name="t", glyphs=style.glyphs, style_id="", habits={**config.DEFAULT_HABITS, **habits})
        img = render_text("nnnn", s, RenderOptions(seed=1, paper="plain", variation=0, font_size=font_size), dpi=100)[0]
        rows = np.nonzero((np.asarray(img.convert("L")) < 150).any(axis=1))[0]
        return rows.max() - rows.min()
    assert ink_height({"size_on_rule": 0.5}) > 1.2 * ink_height({"size_on_rule": 0.3})
    assert ink_height({"size_on_rule": 0.5}, 0.3) == ink_height({"size_on_rule": 0.3}, 0.3)


def test_the_same_letter_is_never_drawn_twice_the_same(style):
    g = style.glyphs[0]
    rng = random.Random(1)
    a, b = (np.asarray(_prepare(g, 1.0, rng, 0.6, None, 0).image) for _ in range(2))
    assert a.shape != b.shape or np.abs(a.astype(int) - b.astype(int)).mean() > 1


def test_phone_photo_look():
    page = Image.new("RGB", (400, 560), (250, 248, 240))
    photo = as_phone_photo(page, random.Random(1))
    a = np.asarray(photo).astype(int)
    assert photo.width > page.width and photo.height > page.height  # desk around the page
    assert a[0, 0].mean() < 200  # corner = desk, not paper
    centre = a[a.shape[0] // 2 - 20:a.shape[0] // 2 + 20, a.shape[1] // 2 - 20:a.shape[1] // 2 + 20]
    assert centre.std() > 0.5  # paper texture and noise, not one flat colour
