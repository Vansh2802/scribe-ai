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


# ---------------------------------------------------------------------------
# Word sheet: common words written once (or a few times) as whole words.
# Rendering pastes them in whole, so they look exactly like the user's own
# writing. The most frequent words come first and get several copies, so
# repeated words ("the", "of") don't all look the same.
# ---------------------------------------------------------------------------
WORDS: list[str] = (
    "the of and to in is that for it as with on are be this by an or can The "
    "from which not at they we was will has have use used also more each its all "
    "their one these other when data so but if then than only between such into "
    "been there how what where why many most some new two first time way system "
    "example using because both very after before should must may like make number "
    "part same different process user file code run It This In We They These For"
).split()


@dataclass(frozen=True)
class WordLabelSpec:
    """Where a word is printed (small, above its boxes)."""
    word: str
    page: int
    x_mm: float
    y_mm: float  # baseline of the printed label


def word_copies(index: int) -> int:
    """How many boxes the word at this position in WORDS gets."""
    return config.WORD_TOP_COPIES if index < config.WORD_TOP_N else 1


def word_box_width_mm(word: str) -> float:
    """Long words get wider boxes."""
    return max(config.WORD_BOX_MIN_W_MM, config.WORD_BOX_EXTRA_MM + config.WORD_BOX_MM_PER_LETTER * len(word))


def _flow_words(words: list[tuple[str, int]], first_page: int,
                max_pages: int | None = None) -> tuple[list[BoxSpec], list[WordLabelSpec]]:
    """Place (word, copies) pairs left to right, row by row, page by page.
    All copies of one word stay on the same row, under one printed label.
    Words that don't fit in `max_pages` pages are left out."""
    boxes: list[BoxSpec] = []
    labels: list[WordLabelSpec] = []
    left, right = config.WORD_GRID_LEFT_MM, config.WORD_GRID_RIGHT_MM
    rows = int((config.WORD_GRID_BOTTOM_MM - config.GRID_TOP_MM) // config.WORD_ROW_H_MM)
    page, row, x = first_page, 0, left
    for word, n in words:
        w = word_box_width_mm(word)
        width = n * w + (n - 1) * config.BOX_GAP_MM
        if x + width > right:  # next row (and next page when the page is full)
            row, x = row + 1, left
            if row == rows:
                page, row = page + 1, 0
        if max_pages is not None and page >= first_page + max_pages:
            break
        top = config.GRID_TOP_MM + row * config.WORD_ROW_H_MM
        labels.append(WordLabelSpec(word, page, x, top + config.WORD_LABEL_H_MM - 1))
        for v in range(n):
            bx = x + v * (w + config.BOX_GAP_MM)
            boxes.append(BoxSpec(word, v, page, bx, top + config.WORD_LABEL_H_MM, w, config.WORD_BOX_H_MM))
        x += width + config.WORD_GROUP_GAP_MM
    return boxes, labels


def get_word_layout() -> tuple[list[BoxSpec], list[WordLabelSpec]]:
    """Every box of the word sheet.

    Word pages are numbered after the letter pages (page = num_pages() + k), so
    the page-code squares tell a word page from a letter page.
    """
    return _flow_words([(w, word_copies(i)) for i, w in enumerate(WORDS)], num_pages())


def num_word_pages() -> int:
    """Number of word-sheet pages."""
    boxes, _ = get_word_layout()
    return max(b.page for b in boxes) - num_pages() + 1


def is_word_page(page: int) -> bool:
    """True for a word-sheet page index (they come after the letter pages)."""
    return page >= num_pages()


# ---------------------------------------------------------------------------
# Assignment word page: ONE extra page with the subject words of one
# assignment ("container", "Docker" ...), chosen by assignment.subject_words().
# Its words change with every assignment, so the list is stored with the
# style; its page code is the last one (after the word sheet).
# ---------------------------------------------------------------------------
def extra_page() -> int:
    """Page index of the assignment word page."""
    return num_pages() + num_word_pages()


def get_extra_layout(words: list[str]) -> tuple[list[BoxSpec], list[WordLabelSpec]]:
    """Boxes of the assignment word page. The first EXTRA_TOP_N words (the most
    used) get EXTRA_TOP_COPIES boxes; words that don't fit on the page are left out."""
    pairs = [(w, config.EXTRA_TOP_COPIES if i < config.EXTRA_TOP_N else 1) for i, w in enumerate(words)]
    return _flow_words(pairs, extra_page(), max_pages=1)


def fit_extra_words(words: list[str]) -> list[str]:
    """The words (in order) that fit on the assignment word page."""
    placed = {lb.word for lb in get_extra_layout(words)[1]}
    return [w for w in words if w in placed]
