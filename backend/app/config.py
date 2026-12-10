"""
Central configuration for WriteLike AI.

Every "magic number" in the project (DPI, box sizes, jitter amounts, paths ...)
lives here so there is ONE place to look and change things.

Units:
    *_MM   -> millimetres (page geometry, shared by template + segmentation)
    *_PX   -> pixels at the DPI mentioned next to it
"""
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
MAX_UPLOAD_FILES: int = 3
ALLOWED_IMAGE_TYPES: set[str] = {"image/jpeg", "image/png", "image/jpg"}
MAX_TEXT_CHARS: int = 5000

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
BASELINE_JITTER_PX: float = 1.5    # +-1.5 px at 300 DPI (scaled to render DPI)
DRIFT_AMPLITUDE_PX: float = 4.0    # slow sine drift of the baseline (300 DPI px)
DRIFT_WAVELENGTH_MM: float = 120.0
LETTER_SPACING_MM: float = 0.3     # base gap between letters
LETTER_SPACING_JITTER_MM: float = 0.35
WORD_SPACING_MM: float = 3.2       # base gap between words (scaled with x-height)
WORD_SPACING_JITTER: float = 0.25  # +-25 % of word gap
OPACITY_MIN: float = 0.82          # per-word opacity range at variation=1
UPPER_FROM_LOWER_SCALE: float = 1.3  # fallback: lowercase glyph used for uppercase
LOWER_FROM_UPPER_SCALE: float = 0.78

# Fallback font for characters with no glyph at all (Windows fonts first).
FALLBACK_FONTS: list[str] = ["segoepr.ttf", "arial.ttf", "DejaVuSans.ttf"]
DEFAULT_INK_RGB: tuple[int, int, int] = (25, 35, 110)
