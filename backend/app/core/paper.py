"""Paper backgrounds: ruled (Indian notebook style), plain, or grid."""
from PIL import Image, ImageDraw

from app import config
from app.core.charset import mm_to_px


def make_paper(kind: str = "ruled", size: str = "A4", dpi: int = config.RENDER_DPI,
               line_spacing_mm: float = config.DEFAULT_LINE_SPACING_MM,
               margin_top_mm: float = config.DEFAULT_MARGIN_TOP_MM) -> tuple[Image.Image, list[int]]:
    """Create a blank page.

    Returns (RGBA image, y-coordinates of each writing line in px).
    The writing-line positions are returned for every paper kind so the
    renderer can always place text on them (lines are just invisible on
    plain paper).
    """
    if kind not in {"ruled", "plain", "grid"}:
        raise ValueError(f"Unknown paper kind: {kind}")
    w_mm, h_mm = config.PAGE_SIZES_MM[size]
    W, H = round(mm_to_px(w_mm, dpi)), round(mm_to_px(h_mm, dpi))
    img = Image.new("RGBA", (W, H), (*config.PAPER_COLOR, 255))
    d = ImageDraw.Draw(img)
    step = mm_to_px(line_spacing_mm, dpi)
    lw = max(1, round(mm_to_px(config.RULE_WIDTH_MM, dpi)))

    # Writing lines: from the top margin down to the bottom margin.
    lines: list[int] = []
    y = mm_to_px(margin_top_mm, dpi)
    bottom = H - mm_to_px(config.MARGIN_BOTTOM_MM, dpi)
    while y <= bottom:
        lines.append(round(y))
        y += step

    if kind == "ruled":
        for ly in lines:
            d.line([(0, ly), (W, ly)], fill=config.RULE_COLOR, width=lw)
        mx = mm_to_px(config.MARGIN_LINE_X_MM, dpi)
        d.line([(mx, 0), (mx, H)], fill=config.MARGIN_LINE_COLOR, width=lw + 1)
    elif kind == "grid":
        cell = step / 2
        x = 0.0
        while x < W:
            d.line([(x, 0), (x, H)], fill=config.GRID_COLOR, width=1)
            x += cell
        y = lines[0] % cell if lines else 0.0
        while y < H:
            d.line([(0, y), (W, y)], fill=config.GRID_COLOR, width=1)
            y += cell
    return img, lines
