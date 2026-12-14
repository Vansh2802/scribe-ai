"""CLI: give styles that have no owner to a user account.

Styles made before accounts existed, or with scripts/process_scan.py, are on
disk but have no owner in MongoDB, so nobody sees them in the app. This hands
all of them to one user. Register in the app first, then run (from backend/):

    python scripts/claim_styles.py --email you@example.com
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core import db, style_store  # noqa: E402


def claim_unowned(email: str) -> list[str]:
    """Give every unowned style on disk to the user with this email. Returns their ids."""
    user = db.find_user_by_email(email.strip().lower())
    if user is None:
        raise SystemExit(f"No account for {email}. Register in the app first.")
    owned = db.owned_style_ids()
    claimed = []
    for s in style_store.list_styles():
        if s["style_id"] not in owned:
            db.add_style(s["style_id"], str(user["_id"]), s["name"])
            claimed.append(s["style_id"])
    return claimed


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--email", required=True, help="the account that should own the styles")
    args = parser.parse_args()
    ids = claim_unowned(args.email)
    print(f"Gave {len(ids)} style(s) to {args.email}: {', '.join(ids) or '-'}")


if __name__ == "__main__":
    main()
