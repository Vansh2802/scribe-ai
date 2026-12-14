"""CLI: generate the printable template PDF and the word sheet PDF.

Usage (from backend/):  python scripts/make_template.py [--out PATH]
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # make `app` importable

from app import config  # noqa: E402
from app.core.charset import num_pages, num_word_pages  # noqa: E402
from app.core.template import build_template_pdf, build_word_sheet_pdf  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=config.TEMPLATE_PDF_PATH)
    args = parser.parse_args()
    path = build_template_pdf(args.out)
    print(f"Template written: {path} ({num_pages()} pages)")
    words = build_word_sheet_pdf(args.out.with_name(config.WORD_SHEET_PDF_PATH.name))
    print(f"Word sheet written: {words} ({num_word_pages()} pages)")


if __name__ == "__main__":
    main()
