"""CLI: render text in a saved handwriting style to PNG + PDF.

Usage (from backend/):
    python scripts/render_text.py --style <id> --text "Hello world" --out storage/outputs/
"""
import argparse
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import config  # noqa: E402
from app.core.render import render_text, save_pdf, save_png  # noqa: E402
from app.core.style_store import load_style  # noqa: E402
from app.models.schemas import RenderOptions  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--style", required=True)
    parser.add_argument("--text", help="text to write (or use --file)")
    parser.add_argument("--file", type=Path, help="read text from a UTF-8 file")
    parser.add_argument("--out", type=Path, default=config.OUTPUTS_DIR)
    parser.add_argument("--paper", default="ruled", choices=["ruled", "plain", "grid"])
    parser.add_argument("--variation", type=float, default=0.6)
    parser.add_argument("--ink", default=None, help="hex colour, e.g. #1a237e")
    parser.add_argument("--seed", type=int, default=None)
    parser.add_argument("--joined", action="store_true", help="link lowercase letters (cursive prototype)")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    text = args.file.read_text(encoding="utf-8") if args.file else args.text
    if not text:
        parser.error("give --text or --file")
    opts = RenderOptions(paper=args.paper, variation=args.variation, ink_color=args.ink, seed=args.seed,
                         joined=args.joined)
    pages = render_text(text, load_style(args.style), opts)
    for p in save_png(pages, args.out, stem=f"{args.style}_page"):
        print(f"PNG: {p}")
    print(f"PDF: {save_pdf(pages, args.out / f'{args.style}.pdf')}")


if __name__ == "__main__":
    main()
