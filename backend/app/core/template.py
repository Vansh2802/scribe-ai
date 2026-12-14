"""
Template sheet generation.

Two outputs from the SAME layout (charset.get_layout / get_word_layout /
get_extra_layout):
  * build_template_pdf(), build_word_sheet_pdf(), build_extra_sheet_pdf()
                            -> printable PDFs (ReportLab)
  * render_template_page()  -> the same page as a Pillow image, used by the
                               fake scan generator for testing.

Letter pages and word pages share the frame (corner markers, page-code
squares, header); only the boxes inside differ.
"""
import io
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas

from app import config
from app.core.charset import (extra_page, get_extra_layout, get_layout, get_word_layout, is_word_page, mm_to_px,
                              num_pages, num_word_pages)

TITLE = "WriteLike AI - Handwriting Sample Sheet"
INSTRUCTIONS = ("Use a black/blue pen. Write one character per box, sitting on the "
                "dotted line. Don't touch the borders.")
WORD_TITLE = "WriteLike AI - Word Sheet"
WORD_INSTRUCTIONS = ("Write each word in your normal handwriting, once per box, sitting on the "
                     "dotted line. Don't touch the borders.")
EXTRA_TITLE = "WriteLike AI - Words of this assignment"
EXTRA_FOOTER = (f"Sheet ID: {config.EXTRA_SHEET_ID}    Upload it to the same style you downloaded it from, "
                "before making another one.")
LABEL_GRAY = 0.55        # 0 = black, 1 = white (ReportLab gray level)
BORDER_GRAY = 0.70
GUIDE_GRAY = 0.80


def _page_code_bits(page: int) -> list[bool]:
    """Which page-code squares are filled for a 0-based page index."""
    value = page + 1
    return [bool(value >> i & 1) for i in range(len(config.PAGE_CODE_SLOTS_MM))]


def _Y(y_mm: float) -> float:
    """ReportLab's origin is bottom-left; our layout uses top-left."""
    return (config.PAGE_SIZES_MM[config.TEMPLATE_PAGE][1] - y_mm) * mm


def _pdf_frame(c: canvas.Canvas, page: int, title: str, instructions: str, footer: str) -> None:
    """Corner markers, page-code squares and header of one page."""
    Y = _Y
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
    c.drawString(22 * mm, Y(15), title)
    c.setFont("Helvetica", 9)
    c.drawString(22 * mm, Y(21), instructions)
    c.setFillGray(0.35)
    c.drawString(22 * mm, Y(27), footer)


def _pdf_boxes(c: canvas.Canvas, boxes: list) -> None:
    """Box borders and their dotted baseline guides."""
    Y = _Y
    for b in boxes:
        c.setStrokeGray(BORDER_GRAY)
        c.setLineWidth(0.5)
        c.setDash()
        c.rect(b.x_mm * mm, Y(b.y_mm + b.h_mm), b.w_mm * mm, b.h_mm * mm, stroke=1, fill=0)
        c.setStrokeGray(GUIDE_GRAY)
        c.setLineWidth(0.4)
        c.setDash(1, 2)
        c.line((b.x_mm + 1) * mm, Y(b.baseline_y_mm), (b.x_mm + b.w_mm - 1) * mm, Y(b.baseline_y_mm))
    c.setDash()


def build_template_pdf(path: Path) -> Path:
    """Write the printable letter template PDF to `path` and return the path."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    c = canvas.Canvas(str(path), pagesize=A4)
    boxes, labels = get_layout()
    total = num_pages()
    Y = _Y
    for page in range(total):
        _pdf_frame(c, page, TITLE, INSTRUCTIONS, f"Sheet ID: {config.SHEET_ID}    Page {page + 1} of {total}")

        # --- labels ---
        c.setFillGray(LABEL_GRAY)
        c.setFont("Helvetica", 11)
        for lb in labels:
            if lb.page == page:
                c.drawString((lb.x_mm + 1) * mm, Y(lb.y_mm + 1.5), lb.char)

        _pdf_boxes(c, [b for b in boxes if b.page == page])
        c.showPage()
    c.save()
    return path


def _word_footer(page: int) -> str:
    k, total = page - num_pages() + 1, num_word_pages()
    return f"Sheet ID: {config.WORD_SHEET_ID}    Word page {k} of {total}"


def _pdf_word_page(c: canvas.Canvas, page: int, boxes: list, labels: list, title: str, footer: str) -> None:
    """One page of whole-word boxes, each word printed small above its boxes."""
    _pdf_frame(c, page, title, WORD_INSTRUCTIONS, footer)
    c.setFillGray(LABEL_GRAY)
    c.setFont("Helvetica", 9)
    for lb in labels:
        if lb.page == page:
            c.drawString((lb.x_mm + 0.5) * mm, _Y(lb.y_mm), lb.word)
    _pdf_boxes(c, [b for b in boxes if b.page == page])
    c.showPage()


def build_word_sheet_pdf(path: Path) -> Path:
    """Write the printable word sheet PDF to `path` and return the path."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    c = canvas.Canvas(str(path), pagesize=A4)
    boxes, labels = get_word_layout()
    for page in range(num_pages(), num_pages() + num_word_pages()):
        _pdf_word_page(c, page, boxes, labels, WORD_TITLE, _word_footer(page))
    c.save()
    return path


def build_extra_sheet_pdf(words: list[str]) -> bytes:
    """The assignment word page for these words, as PDF bytes (made per assignment, never cached)."""
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    boxes, labels = get_extra_layout(words)
    _pdf_word_page(c, extra_page(), boxes, labels, EXTRA_TITLE, EXTRA_FOOTER)
    c.save()
    return buf.getvalue()


def _gray255(level: float) -> int:
    return int(round(level * 255))


def render_template_page(page: int, dpi: int = config.SCAN_DPI,
                         extra_words: list[str] | None = None) -> Image.Image:
    """Render one template page as an RGB Pillow image (same geometry as the PDF).
    `extra_words` are the words of the assignment word page, if that is the page.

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
    words = is_word_page(page)
    extra = page == extra_page()
    if extra:
        title, footer = EXTRA_TITLE, EXTRA_FOOTER
    elif words:
        title, footer = WORD_TITLE, _word_footer(page)
    else:
        title, footer = TITLE, f"Sheet ID: {config.SHEET_ID}    Page {page + 1} of {num_pages()}"
    d.text((px(22), px(11)), title, fill="black", font=font)
    d.text((px(22), px(18.5)), WORD_INSTRUCTIONS if words else INSTRUCTIONS, fill="black", font=small)
    d.text((px(22), px(24.5)), footer, fill=(90, 90, 90), font=small)

    lab = _gray255(LABEL_GRAY)
    if words:
        boxes, word_labels = get_extra_layout(extra_words or []) if extra else get_word_layout()
        for wl in word_labels:
            if wl.page == page:
                d.text((px(wl.x_mm + 0.5), px(wl.y_mm)), wl.word, fill=(lab,) * 3, font=small, anchor="ls")
    else:
        boxes, labels = get_layout()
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
