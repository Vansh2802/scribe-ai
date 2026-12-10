"""CLI: scanned template pages -> saved style profile.

Usage (from backend/):
    python scripts/process_scan.py storage/fake_scans/*.png --name test --debug
"""
import argparse
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import config  # noqa: E402
from app.core.segment import process_scan  # noqa: E402
from app.core.style_store import save_style  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("images", nargs="+", type=Path)
    parser.add_argument("--name", default="My handwriting")
    parser.add_argument("--debug", action="store_true", help="write debug overlay images")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    debug_dir = config.OUTPUTS_DIR / "debug" if args.debug else None
    profile = save_style(process_scan(args.images, args.name, debug_dir))
    print(f"\nStyle saved: {profile.style_id}  ({profile.name})")
    print(f"Glyphs found: {len(profile.glyphs)}")
    print(f"Missing chars: {''.join(profile.missing_chars) or 'none'}")
    print(f"Avg x-height: {profile.avg_x_height:.1f}px")
    for w in profile.warnings:
        print(f"WARNING: {w}")
    if debug_dir:
        print(f"Debug images in: {debug_dir}")


if __name__ == "__main__":
    main()
