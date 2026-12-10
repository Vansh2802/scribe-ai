"""Tests for charset layout and template PDF generation."""
from app import config
from app.core.charset import CHARSET, get_layout, num_pages, safe_name
from app.core.template import build_template_pdf


def test_charset_contents():
    assert len(CHARSET) == 26 + 26 + 10 + 15
    assert len(set(CHARSET)) == len(CHARSET)


def test_safe_names_unique_case_insensitive():
    names = [safe_name(c).lower() for c in CHARSET]  # Windows ignores case
    assert len(set(names)) == len(names)
    assert safe_name("?") == "punct_question"
    assert all(ch not in n for n in names for ch in '<>:"/\\|?*')


def test_layout_one_box_per_char_variant_and_on_page():
    boxes, labels = get_layout()
    assert len(boxes) == len(CHARSET) * config.VARIANTS_PER_CHAR
    assert len(labels) == len(CHARSET)
    w, h = config.PAGE_SIZES_MM["A4"]
    for b in boxes:
        assert 0 <= b.page < num_pages()
        assert 0 < b.x_mm and b.x_mm + b.w_mm < w
        # boxes stay clear of the marker rows
        assert b.y_mm > config.MARKER_POSITIONS_MM[0][1] + config.MARKER_SIZE_MM
        assert b.y_mm + b.h_mm < config.MARKER_POSITIONS_MM[2][1]


def test_build_template_pdf(tmp_path):
    path = build_template_pdf(tmp_path / "t.pdf")
    data = path.read_bytes()
    assert data.startswith(b"%PDF")
    # every page object contains "/Type /Page"; the page tree has "/Type /Pages"
    assert data.count(b"/Type /Page") - data.count(b"/Type /Pages") == num_pages()
