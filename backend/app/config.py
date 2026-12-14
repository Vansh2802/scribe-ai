"""
Central configuration for WriteLike AI.

Every "magic number" in the project (DPI, box sizes, jitter amounts, paths ...)
lives here so there is ONE place to look and change things.

Units:
    *_MM   -> millimetres (page geometry, shared by template + segmentation)
    *_PX   -> pixels at the DPI mentioned next to it
"""
import os
from pathlib import Path

# --------------------------------------------------------------------------
# Paths
# --------------------------------------------------------------------------
BACKEND_DIR: Path = Path(__file__).resolve().parent.parent  # .../backend
STORAGE_DIR: Path = BACKEND_DIR / "storage"
STYLES_DIR: Path = STORAGE_DIR / "styles"
OUTPUTS_DIR: Path = STORAGE_DIR / "outputs"
FAKE_SCANS_DIR: Path = STORAGE_DIR / "fake_scans"
TEMPLATE_PDF_PATH: Path = STORAGE_DIR / "template.pdf"

# --------------------------------------------------------------------------
# Database and accounts
# --------------------------------------------------------------------------
# Secrets come from environment variables so they never get committed.
MONGO_URL: str = os.environ.get("WRITELIKE_MONGO_URL", "mongodb://localhost:27017")
MONGO_DB_NAME: str = os.environ.get("WRITELIKE_DB", "writelike")
MONGO_TIMEOUT_MS: int = 3000          # fail fast if MongoDB isn't running
DEV_SECRET: str = "dev-only-secret-change-me-before-deploying"  # >= 32 bytes for HS256
JWT_SECRET: str = os.environ.get("WRITELIKE_SECRET", DEV_SECRET)
JWT_ALGORITHM: str = "HS256"
TOKEN_DAYS: int = 7                   # how long a login lasts
AUTH_COOKIE: str = "writelike_token"  # httpOnly cookie that carries the login token
COOKIE_SECURE: bool = os.environ.get("WRITELIKE_COOKIE_SECURE") == "1"  # set to 1 when served over HTTPS
PASSWORD_MIN_LEN: int = 8
PASSWORD_MAX_BYTES: int = 72          # bcrypt only looks at the first 72 bytes

# --------------------------------------------------------------------------
# Page geometry (A4 portrait)
# --------------------------------------------------------------------------
PAGE_SIZES_MM: dict[str, tuple[float, float]] = {"A4": (210.0, 297.0)}
TEMPLATE_PAGE: str = "A4"
SCAN_DPI: int = 300  # canonical resolution of a deskewed scan

SHEET_ID: str = "WL1"  # printed on every template page (layout version)

# --------------------------------------------------------------------------
# Alignment markers: 4 solid black squares, one in each corner.
# Values are the TOP-LEFT corner of each square, in mm from the page top-left.
# --------------------------------------------------------------------------
MARKER_SIZE_MM: float = 10.0
MARKER_POSITIONS_MM: list[tuple[float, float]] = [
    (8.0, 8.0),      # top-left
    (192.0, 8.0),    # top-right
    (8.0, 279.0),    # bottom-left
    (192.0, 279.0),  # bottom-right
]

# Page-number code: small squares at the top centre. Square i is filled when
# bit i of the (1-based) page number is set. Lets the backend tell pages apart
# even if the user uploads them in the wrong order.
PAGE_CODE_SLOTS_MM: list[tuple[float, float]] = [(97.0, 4.0), (103.0, 4.0), (109.0, 4.0)]
PAGE_CODE_SIZE_MM: float = 4.0

# --------------------------------------------------------------------------
# Character grid
# --------------------------------------------------------------------------
VARIANTS_PER_CHAR: int = 3
GRID_TOP_MM: float = 34.0       # first row starts here (below header text)
GROUPS_PER_ROW: int = 3         # how many characters share one printed row
ROWS_PER_PAGE: int = 11
LABEL_W_MM: float = 7.0         # space for the printed character label
BOX_W_MM: float = 15.0
BOX_H_MM: float = 18.0
BOX_GAP_MM: float = 2.0         # gap between boxes of the same character
GROUP_GAP_MM: float = 4.0       # gap between two character groups in a row
ROW_H_MM: float = 21.0          # vertical pitch between rows
BASELINE_RATIO: float = 0.70    # baseline guide at 70% of box height

# --------------------------------------------------------------------------
# Segmentation (scan -> glyphs)
# --------------------------------------------------------------------------
BOX_INNER_MARGIN_MM: float = 1.2     # crop this much inside each box border
INK_CONTRAST_THRESHOLD: int = 70     # pixel must be this much darker than paper
MIN_COMPONENT_AREA_PX: int = 25      # smaller ink blobs are treated as noise
MIN_GLYPH_INK_PX: int = 60           # fewer ink pixels than this = empty box
BORDER_TOUCH_PX: int = 2             # ink this close to crop edge = warning
GLYPH_PAD_PX: int = 3                # padding kept around a trimmed glyph
# Marker detection: area of a marker as a fraction of the whole image.
MARKER_MIN_AREA_FRAC: float = 0.0004
MARKER_MAX_AREA_FRAC: float = 0.01
MARKER_MIN_FILL: float = 0.80        # contour area / bounding-rect area
MARKER_MAX_ASPECT_DIFF: float = 0.35  # |w/h - 1| allowed

# Lowercase letters with no ascender/descender: used to measure x-height.
X_HEIGHT_CHARS: str = "acemnorsuvwxz"

# --------------------------------------------------------------------------
# Upload limits (API)
# --------------------------------------------------------------------------
MAX_UPLOAD_BYTES: int = 15 * 1024 * 1024
MAX_UPLOAD_FILES: int = 6            # template scans: 3 letter pages + 3 word pages
MAX_SAMPLE_FILES: int = 10           # free handwriting samples
ALLOWED_IMAGE_TYPES: set[str] = {"image/jpeg", "image/png", "image/jpg", "application/pdf"}
MAX_TEXT_CHARS: int = 20000          # a full assignment
MAX_PDF_PAGES: int = 20
PDF_RENDER_DPI: int = 200            # PDF pages are rasterised at this resolution

# --------------------------------------------------------------------------
# Convert an assignment (PDF / Word / text file -> handwritten pages)
# --------------------------------------------------------------------------
ASSIGNMENT_EXTENSIONS: set[str] = {".pdf", ".docx", ".txt", ".md"}
MIN_NOTE_PHOTOS: int = 3             # the Convert page asks for at least 3 photos of your notes
PARAGRAPH_SHORT_LINE: float = 0.7    # a PDF line shorter than 70 % of the longest ends its paragraph
PARAGRAPH_GAP: float = 1.5           # a gap above a PDF line > 1.5x the usual line step = blank line
PREVIEW_JPEG_QUALITY: int = 80       # all-pages preview is sent as JPEG (smaller than PNG)

# --------------------------------------------------------------------------
# Habit learning (free handwriting pages -> style statistics)
# --------------------------------------------------------------------------
# Ink detection on phone photos (see learn.ink_mask):
#   1. divide the photo by its own paper colour -> white paper, no shadows / warm light
#   2. ink = clearly darker than the paper around it
#   3. drop long straight lines (ruled lines, margins) and clearly red marks (teacher's ticks)
PAPER_KERNEL_FRAC: float = 0.025     # paper estimate: closing with a disk this wide (fraction of width)
PAPER_MIN_BRIGHTNESS: float = 0.6    # darker "paper" than 60 % of the page median = table/shadow, ignored
INK_DARKNESS_MIN: int = 70           # normalised darkness (0-255) needed to count as ink
RULE_MIN_LEN_FRAC: float = 0.10      # straight runs longer than 10 % of the page = printed rules
RULE_TOLERANCE_PX: int = 5           # rules may bend this much (photo of a curved page)
RED_MARK_MIN: int = 50               # red minus blue (normalised) above this = red mark, not your pen
PEN_CORE_PERCENTILE: float = 70.0    # pen colour = median of the darkest 30 % of ink pixels
RULE_FAINT_DARKNESS: int = 20        # ruled lines are faint: anything this much darker than paper
RULE_LEN_FRAC: float = 0.25          # a ruled line is at least 1/4 of the page wide
RULE_MIN_LINES: int = 8              # a page needs this many ruled lines to measure their gap
# Phone photos wash pen colours out, so the measured colour is snapped to the
# nearest common pen (RGB). Below PEN_GREY_CHROMA the ink counts as black.
PEN_COLOURS: dict[str, tuple[int, int, int]] = {
    "blue": (28, 48, 135),
    "black": (32, 32, 38),
    "red": (175, 32, 38),
    "green": (25, 105, 55),
}
PEN_GREY_CHROMA: int = 12            # max(R,G,B) - min(R,G,B) of the measured ink
MIN_WORD_AREA_FRAC: float = 0.00002  # word blobs smaller than this (of page area) = noise
MAX_WORD_HEIGHT_FRAC: float = 0.12   # taller blobs are diagrams/boxes, ignored
SLANT_SEARCH_DEG: int = 35           # search slant in [-35, +35] degrees
CROSSOUT_DENSITY: float = 0.45       # word box this full of ink = scribbled out
PAGE_EDGE_IGNORE_FRAC: float = 0.02  # ignore this frame around each page
CROSSOUT_REL_DENSITY: float = 1.2    # scribble: denser than 1.2x a normal word...
CROSSOUT_REL_BAND: float = 1.3       # ...and middle band 1.35x taller than x-height
STRIKE_MIN_WORD_XH: float = 2.5      # only words wider than 2.5 x-heights are checked
STRIKE_MIN_LEN_XH: float = 1.5       # strike line: horizontal run >= 1.5 x-heights
STRIKE_WAVE_TOLERANCE_XH: float = 0.2  # strike lines may wave up/down this much (x-heights)
STRIKE_BAND_MARGIN: float = 0.2     # ignore the top/bottom 20 % of the letters: joining strokes run there
FLAT_BLOB_MAX_H: float = 0.6        # blobs flatter than 0.6 letter heights and long = bits of ruled line
STRIKE_MIN_COVER: float = 0.65        # ...covering at least 65 % of the word width
MIN_WORDS_FOR_STATS: int = 8         # fewer words -> fall back to defaults
TILT_MIN_SPAN_XH: float = 10.0      # tilt is only measured on lines wider than 10 x-heights
SIZE_MIN_WORD_XH: float = 2.0       # size changes: only words at least 2 x-heights wide (not '1.' or '-')

# Defaults (used when nothing was learned). Ratios are relative to x-height.
DEFAULT_HABITS: dict[str, float] = {
    "slant_deg": 0.0,           # + = leaning right
    "word_gap_ratio": 1.0,      # word gap / x-height
    "letter_gap_ratio": 0.12,   # letter gap / x-height
    "size_variation": 0.06,     # std of word size / mean size
    "baseline_wobble": 0.08,    # std of word baseline offset / x-height
    "line_tilt_deg": 0.6,       # std of whole-line tilt
    "crossout_rate": 0.0,       # crossed-out words per word written
    "size_on_rule": 0.38,       # x-height / ruled-line gap (= DEFAULT_FONT_SIZE)
    "blank_line_rate": 0.0,     # share of new lines that skip a ruled line
}
BLANK_LINE_HABIT_MIN: float = 0.2  # skip this often or more -> leave an empty line between paragraphs

# Mistakes: a crossed-out "typo" word written before the real word.
MISTAKE_RATE_CAP: float = 0.03       # never more than 3 % of words
STRIKE_LINES: int = 2                # scribble strokes over a mistake
STRIKE_WIDTH_XH: float = 0.11        # strike stroke width as a fraction of x-height
MAX_EXTRA_SLANT_DEG: float = 15.0    # cap on slant added on top of the template letters
NO_GLYPH_X_HEIGHT: float = 40.0      # reference size when a style has no letters yet

# --------------------------------------------------------------------------
# AI glyph model (conditional VAE trained on the user's own letters)
# --------------------------------------------------------------------------
GLYPH_MODEL_SIZE: int = 64           # glyphs are resized to 64x64 for the network
GLYPH_LATENT_DIM: int = 16
GLYPH_EMBED_DIM: int = 32
GLYPH_TRAIN_EPOCHS: int = 300
GLYPH_BATCH_SIZE: int = 64
GLYPH_LEARNING_RATE: float = 2e-3
GLYPH_KL_WEIGHT: float = 0.002       # beta in beta-VAE (low = sharper output)
GLYPH_AUG_ROTATE_DEG: float = 6.0    # random augmentation during training
GLYPH_AUG_SCALE: float = 0.08
GLYPH_AUG_SHIFT_PX: int = 3
GLYPH_SAMPLE_TEMPERATURE: float = 0.8  # <1 = closer to your real letters
GLYPH_AI_MIX: float = 0.5            # share of letters drawn from the model
GLYPH_NOISE_SCALE: float = 0.6       # how far new variants wander from your real ones
GLYPH_ALPHA_LOW: float = 0.15        # contrast stretch of model output (soft -> ink-like)
GLYPH_ALPHA_HIGH: float = 0.65

# --------------------------------------------------------------------------
# Rendering (text -> handwritten page)
# --------------------------------------------------------------------------
RENDER_DPI: int = 200     # final output resolution
PREVIEW_DPI: int = 100    # low-res live preview (sharp enough, still fast)

PAPER_COLOR: tuple[int, int, int] = (253, 251, 243)       # off-white
RULE_COLOR: tuple[int, int, int] = (150, 190, 230)        # light blue lines
MARGIN_LINE_COLOR: tuple[int, int, int] = (225, 90, 90)   # red margin line
GRID_COLOR: tuple[int, int, int] = (190, 210, 235)
RULE_WIDTH_MM: float = 0.25
MARGIN_LINE_X_MM: float = 25.0   # red margin line position

DEFAULT_LINE_SPACING_MM: float = 9.0
DEFAULT_FONT_SIZE: float = 0.38   # x-height as a fraction of line spacing
DEFAULT_MARGIN_LEFT_MM: float = 30.0
DEFAULT_MARGIN_RIGHT_MM: float = 15.0
DEFAULT_MARGIN_TOP_MM: float = 25.0
MARGIN_BOTTOM_MM: float = 15.0

# Variation (all multiplied by the 0..1 "variation" option)
SIZE_JITTER: float = 0.04          # +-4 % glyph size
ROTATION_JITTER_DEG: float = 2.0   # +-2 degrees
# Every letter is drawn a little differently each time (like a real hand):
WARP_AMPLITUDE: float = 0.035      # smooth bend of the letter, as a fraction of its height
WARP_GRID: int = 3                 # bend points per side (3 = gentle, low-frequency bends)
WIDTH_JITTER: float = 0.06         # +-6 % narrower/wider
INK_PRESSURE_MIN: float = 0.82     # lightest pen pressure (alpha factor) at full variation

# "Phone photo" look (core/photo.py)
PHOTO_DESK_MARGIN: float = 0.04       # desk visible around the page, fraction of page size
PHOTO_DESK_COLOURS: list[tuple[int, int, int]] = [(92, 70, 52), (60, 60, 64), (150, 125, 95), (35, 35, 38)]
PHOTO_PERSPECTIVE: float = 0.018      # corners move up to 1.8 % of the page width
PHOTO_VIGNETTE: float = 0.35          # how much darker the corners are than the centre
PHOTO_SHADOW: float = 0.3             # darkest shadow at the page edge
PHOTO_COLOUR_CAST: float = 0.06       # +-6 % red vs blue (warm lamp / daylight)
PHOTO_PAPER_TEXTURE: float = 0.012    # paper blotchiness
PHOTO_BLUR_PX: float = 0.6
PHOTO_NOISE: float = 3.0              # camera noise (grey levels)
PHOTO_JPEG_QUALITY: int = 82
BASELINE_JITTER_PX: float = 1.5    # +-1.5 px at 300 DPI (scaled to render DPI)
DRIFT_AMPLITUDE_PX: float = 4.0    # slow sine drift of the baseline (300 DPI px)
DRIFT_WAVELENGTH_MM: float = 120.0
MAX_LINE_DRIFT: float = 0.15      # a line never drifts more than 15 % of the line spacing off its rule
LETTER_SPACING_MM: float = 0.3     # base gap between letters
LETTER_SPACING_JITTER_MM: float = 0.35
WORD_SPACING_MM: float = 3.2       # base gap between words (scaled with x-height)
WORD_SPACING_JITTER: float = 0.25  # +-25 % of word gap
OPACITY_MIN: float = 0.82          # per-word opacity range at variation=1
# Joined writing (CPU prototype, core/joins.py): short pen strokes link
# neighbouring lowercase letters. Not a trained cursive model.
JOIN_ANCHOR_ZONE_XH: float = 0.3     # look this far (x-heights) into a letter's edge for its exit/entry
JOIN_EXTRA_GAP_XH: float = 0.15      # extra room between joined letters for the connector
JOIN_MAX_GAP_XH: float = 1.2         # wider gaps than this are left unjoined
JOIN_SAG_XH: float = 0.06            # connectors dip slightly below the straight line
JOIN_SUPERSAMPLE: int = 4            # draw connectors 4x bigger then shrink = smooth edges
JOIN_TOP_EXIT: str = "bovw"          # these letters leave from the top of the x-height...
JOIN_TOP_ENTRY: str = "acdgoqs"      # ...and these are entered at the top; others at the baseline
JOIN_DEFAULT_PEN_PX: float = 6.0     # pen width (300 DPI px) if it can't be measured
UPPER_FROM_LOWER_SCALE: float = 1.3  # fallback: lowercase glyph used for uppercase
LOWER_FROM_UPPER_SCALE: float = 0.78

# Fallback font for characters with no glyph at all (Windows fonts first).
FALLBACK_FONTS: list[str] = ["segoepr.ttf", "arial.ttf", "DejaVuSans.ttf"]
DEFAULT_INK_RGB: tuple[int, int, int] = (25, 35, 110)

# --- Word bank: whole words from the word sheet, pasted in by core/render.py ---
WORD_BANK_X_HEIGHT = 40          # every saved word is scaled so its x-height is this many px
WORD_BANK_STRIP = ".,;:!?'\"()[]"  # punctuation written separately around a bank word

# --- Word sheet layout (core/charset.get_word_layout), mm on an A4 page ---
WORD_SHEET_PDF_PATH: Path = STORAGE_DIR / "word_sheet.pdf"
WORD_SHEET_ID: str = "WW1"       # printed on every word page (layout version)
WORD_TOP_N: int = 20             # the most frequent words ...
WORD_TOP_COPIES: int = 3         # ... are written this many times
WORD_BOX_H_MM: float = 15.0
WORD_LABEL_H_MM: float = 4.0     # printed word above its boxes
WORD_ROW_H_MM: float = 21.0      # label + box + gap
WORD_BOX_MIN_W_MM: float = 22.0
WORD_BOX_EXTRA_MM: float = 10.0  # box width = extra + per_letter * letters
WORD_BOX_MM_PER_LETTER: float = 5.5
WORD_GROUP_GAP_MM: float = 6.0
WORD_GRID_LEFT_MM: float = 12.0
WORD_GRID_RIGHT_MM: float = 198.0
WORD_GRID_BOTTOM_MM: float = 276.0  # bottom markers start at 279

# --- Assignment word page (charset.get_extra_layout, assignment.subject_words) ---
EXTRA_SHEET_ID: str = "WA1"      # printed on the page (layout version)
EXTRA_MIN_LETTERS: int = 4       # shorter words are quick to build from letters
EXTRA_MIN_COUNT: int = 2         # a word must appear at least this often to be worth writing
EXTRA_TOP_N: int = 6             # the most used subject words ...
EXTRA_TOP_COPIES: int = 2        # ... are written twice, so repeats don't look identical
