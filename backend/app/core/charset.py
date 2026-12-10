"""
Character set and grid layout.

The layout returned by `get_layout()` is the single source of truth used by
BOTH the template generator (where to draw boxes) and the segmenter (where to
crop boxes). Because both use the same function they can never disagree.
"""
from dataclasses import dataclass
import math

from app import config

LOWER = "abcdefghijklmnopqrstuvwxyz"
UPPER = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
DIGITS = "0123456789"
PUNCT = ".,!?'\":;-()/&@#"

CHARSET: str = LOWER + UPPER + DIGITS + PUNCT
VARIANTS_PER_CHAR: int = config.VARIANTS_PER_CHAR

# Readable, Windows-safe names for punctuation.
_PUNCT_NAMES: dict[str, str] = {
    ".": "period", ",": "comma", "!": "exclam", "?": "question",
    "'": "apostrophe", '"': "quote", ":": "colon", ";": "semicolon",
    "-": "hyphen", "(": "lparen", ")": "rparen", "/": "slash",
    "&": "ampersand", "@": "at", "#": "hash",
}


def safe_name(ch: str) -> str:
    """Return a filesystem-safe name for a character.

    Windows filenames are case-insensitive, so "a" and "A" must NOT map to
    plain "a"/"A". We prefix with the category instead: lower_a, upper_A,
    digit_0, punct_question.
    """
    if ch in LOWER:
        return f"lower_{ch}"
    if ch in UPPER:
        return f"upper_{ch}"
    if ch in DIGITS:
        return f"digit_{ch}"
    if ch in _PUNCT_NAMES:
        return f"punct_{_PUNCT_NAMES[ch]}"
    return f"u{ord(ch):04x}"  # anything else: unicode code point


@dataclass(frozen=True)
class BoxSpec:
    """Position of one handwriting box on the template, in mm (top-left origin)."""
    char: str
    variant: int       # 0 .. VARIANTS_PER_CHAR-1
    page: int          # 0-based page index
    x_mm: float
    y_mm: float
    w_mm: float
    h_mm: float

    @property
    def baseline_y_mm(self) -> float:
        """Y of the dotted baseline guide inside this box."""
        return self.y_mm + self.h_mm * config.BASELINE_RATIO


@dataclass(frozen=True)
class LabelSpec:
    """Where the printed character label goes (left of its 3 boxes)."""
    char: str
    page: int
    x_mm: float
    y_mm: float  # vertical centre of the row


def chars_per_page() -> int:
    """How many characters fit on one template page."""
    return config.GROUPS_PER_ROW * config.ROWS_PER_PAGE


def num_pages() -> int:
    """Number of template pages needed for the whole charset."""
    return math.ceil(len(CHARSET) / chars_per_page())


def _group_width_mm() -> float:
    n = config.VARIANTS_PER_CHAR
    return config.LABEL_W_MM + n * config.BOX_W_MM + (n - 1) * config.BOX_GAP_MM


def _grid_left_mm() -> float:
    """Centre the grid horizontally on the page."""
    page_w, _ = config.PAGE_SIZES_MM[config.TEMPLATE_PAGE]
    g = config.GROUPS_PER_ROW
    total = g * _group_width_mm() + (g - 1) * config.GROUP_GAP_MM
    return (page_w - total) / 2


def get_layout() -> tuple[list[BoxSpec], list[LabelSpec]]:
    """Compute every box and label position for the whole template.

    Characters fill a page row by row, GROUPS_PER_ROW characters per row,
    each character followed by its VARIANTS_PER_CHAR boxes.
    """
    boxes: list[BoxSpec] = []
    labels: list[LabelSpec] = []
    left = _grid_left_mm()
    per_page = chars_per_page()

    for i, ch in enumerate(CHARSET):
        page = i // per_page
        idx_on_page = i % per_page
        row = idx_on_page // config.GROUPS_PER_ROW
        col = idx_on_page % config.GROUPS_PER_ROW

        group_x = left + col * (_group_width_mm() + config.GROUP_GAP_MM)
        row_y = config.GRID_TOP_MM + row * config.ROW_H_MM

        labels.append(LabelSpec(ch, page, group_x, row_y + config.BOX_H_MM / 2))
        for v in range(config.VARIANTS_PER_CHAR):
            bx = group_x + config.LABEL_W_MM + v * (config.BOX_W_MM + config.BOX_GAP_MM)
            boxes.append(BoxSpec(ch, v, page, bx, row_y, config.BOX_W_MM, config.BOX_H_MM))
    return boxes, labels


def mm_to_px(mm: float, dpi: int) -> float:
    """Convert millimetres to pixels at the given DPI."""
    return mm / 25.4 * dpi
