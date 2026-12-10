"""
Template sheet generation.

Two outputs from the SAME layout (charset.get_layout):
  * build_template_pdf()   -> printable PDF (ReportLab), what the user prints
  * render_template_page() -> the same page as a Pillow image, used by the fake
                              scan generator for testing.
"""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas

from app import config
from app.core.charset import get_layout, mm_to_px, num_pages

TITLE = "WriteLike AI - Handwriting Sample Sheet"
INSTRUCTIONS = ("Use a black/blue pen. Write one character per box, sitting on the "
                "dotted line. Don't touch the borders.")
LABEL_GRAY = 0.55        # 0 = black, 1 = white (ReportLab gray level)
BORDER_GRAY = 0.70
GUIDE_GRAY = 0.80


def _page_code_bits(page: int) -> list[bool]:
    """Which page-code squares are filled for a 0-based page index."""
    value = page + 1
    return [bool(value >> i & 1) for i in range(len(config.PAGE_CODE_SLOTS_MM))]


def build_template_pdf(path: Path) -> Path:
    """Write the printable template PDF to `path` and return the path."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    page_w_mm, page_h_mm = config.PAGE_SIZES_MM[config.TEMPLATE_PAGE]
    c = canvas.Canvas(str(path), pagesize=A4)
    boxes, labels = get_layout()
    total = num_pages()

    # ReportLab's origin is bottom-left; our layout uses top-left. Convert y.
    def Y(y_mm: float) -> float:
        return (page_h_mm - y_mm) * mm

    for page in range(total):
        # --- corner markers ---
        c.setFillGray(0)
        s = config.MARKER_SIZE_MM
        for mx, my in config.MARKER_POSITIONS_MM:
            c.rect(mx * mm, Y(my + s), s * mm, s * mm, stroke=0, fill=1)
        # --- page-code squares ---
        ps = config.PAGE_CODE_SIZE_MM
        for (sx, sy), filled in zip(config.PAGE_CODE_SLOTS_MM, _page_code_bits(page)):
            c.setStrokeGray(0.3)
            c.setLineWidth(0.3)
            c.rect(sx * mm, Y(sy + ps), ps * mm, ps * mm, stroke=1, fill=1 if filled else 0)

        # --- header ---
        c.setFillGray(0)
        c.setFont("Helvetica-Bold", 13)
        c.drawString(22 * mm, Y(15), TITLE)
        c.setFont("Helvetica", 9)
        c.drawString(22 * mm, Y(21), INSTRUCTIONS)
        c.setFillGray(0.35)
        c.drawString(22 * mm, Y(27),
                     f"Sheet ID: {config.SHEET_ID}    Page {page + 1} of {total}")

        # --- labels ---
        c.setFillGray(LABEL_GRAY)
        c.setFont("Helvetica", 11)
        for lb in labels:
            if lb.page == page:
                c.drawString((lb.x_mm + 1) * mm, Y(lb.y_mm + 1.5), lb.char)

        # --- boxes + dotted baseline guide ---
        for b in boxes:
            if b.page != page:
                continue
            c.setStrokeGray(BORDER_GRAY)
            c.setLineWidth(0.5)
            c.setDash()
            c.rect(b.x_mm * mm, Y(b.y_mm + b.h_mm), b.w_mm * mm, b.h_mm * mm, stroke=1, fill=0)
            c.setStrokeGray(GUIDE_GRAY)
            c.setLineWidth(0.4)
            c.setDash(1, 2)
            c.line((b.x_mm + 1) * mm, Y(b.baseline_y_mm),
                   (b.x_mm + b.w_mm - 1) * mm, Y(b.baseline_y_mm))
        c.setDash()
        c.showPage()
    c.save()
    return path


def _gray255(level: float) -> int:
    return int(round(level * 255))


def render_template_page(page: int, dpi: int = config.SCAN_DPI) -> Image.Image:
    """Render one template page as an RGB Pillow image (same geometry as the PDF).

    Used to build synthetic "scans" for testing without a printer.
    """
    page_w_mm, page_h_mm = config.PAGE_SIZES_MM[config.TEMPLATE_PAGE]
    W, H = round(mm_to_px(page_w_mm, dpi)), round(mm_to_px(page_h_mm, dpi))
    img = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(img)
    px = lambda v: mm_to_px(v, dpi)  # noqa: E731 - tiny local helper

    s = config.MARKER_SIZE_MM
    for mx, my in config.MARKER_POSITIONS_MM:
        d.rectangle([px(mx), px(my), px(mx + s) - 1, px(my + s) - 1], fill="black")
    ps = config.PAGE_CODE_SIZE_MM
    for (sx, sy), filled in zip(config.PAGE_CODE_SLOTS_MM, _page_code_bits(page)):
        d.rectangle([px(sx), px(sy), px(sx + ps), px(sy + ps)],
                    fill="black" if filled else None, outline=(77, 77, 77), width=1)

    try:
        font = ImageFont.truetype("arial.ttf", int(px(3.5)))
        small = ImageFont.truetype("arial.ttf", int(px(2.6)))
    except OSError:
        font = small = ImageFont.load_default()
    d.text((px(22), px(11)), TITLE, fill="black", font=font)
    d.text((px(22), px(18.5)), INSTRUCTIONS, fill="black", font=small)
    d.text((px(22), px(24.5)), f"Sheet ID: {config.SHEET_ID}    Page {page + 1} of {num_pages()}",
           fill=(90, 90, 90), font=small)

    boxes, labels = get_layout()
    lab = _gray255(LABEL_GRAY)
    for lb in labels:
        if lb.page == page:
            d.text((px(lb.x_mm + 1), px(lb.y_mm - 2.5)), lb.char, fill=(lab,) * 3, font=font)
    bg, gg = _gray255(BORDER_GRAY), _gray255(GUIDE_GRAY)
    for b in boxes:
        if b.page != page:
            continue
        d.rectangle([px(b.x_mm), px(b.y_mm), px(b.x_mm + b.w_mm), px(b.y_mm + b.h_mm)],
                    outline=(bg,) * 3, width=2)
        y = px(b.baseline_y_mm)
        x = px(b.x_mm + 1)
        while x < px(b.x_mm + b.w_mm - 1):  # dotted line
            d.line([x, y, x + px(0.35), y], fill=(gg,) * 3, width=2)
            x += px(1.05)
    return img
