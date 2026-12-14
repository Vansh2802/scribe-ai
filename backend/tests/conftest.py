"""Shared pytest fixtures.

* Storage is redirected to a temp folder so tests never touch real styles.
* MongoDB is replaced by mongomock (in memory), so no database server is needed.
* Fake scans are generated once per test session (they take a few seconds).
"""
import sys
from pathlib import Path

import mongomock
import pytest

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(BACKEND / "scripts"))

from app import config  # noqa: E402
from app.core import db  # noqa: E402

# Done at import time (not in a fixture) so test modules that log in while
# being imported already talk to the fake database.
db.use_database(mongomock.MongoClient()["writelike_test"])


@pytest.fixture(scope="session", autouse=True)
def temp_storage(tmp_path_factory):
    root = tmp_path_factory.mktemp("storage")
    mp = pytest.MonkeyPatch()
    mp.setattr(config, "STORAGE_DIR", root)
    mp.setattr(config, "STYLES_DIR", root / "styles")
    mp.setattr(config, "OUTPUTS_DIR", root / "outputs")
    mp.setattr(config, "TEMPLATE_PDF_PATH", root / "template.pdf")
    mp.setattr(config, "WORD_SHEET_PDF_PATH", root / "word_sheet.pdf")
    yield root
    mp.undo()


@pytest.fixture(scope="session")
def fake_scans(temp_storage) -> list[Path]:
    from make_fake_scan import make_fake_scans
    return make_fake_scans(temp_storage / "fake_scans", seed=7)


@pytest.fixture(scope="session")
def fake_word_scans(temp_storage) -> list[Path]:
    """Photos of a filled-in word sheet (every word written with a font)."""
    from make_fake_scan import make_fake_scans
    return make_fake_scans(temp_storage / "fake_word_scans", seed=11, word_pages=True)


@pytest.fixture(scope="session")
def style(fake_scans):
    """A saved style built from the fake scans."""
    from app.core.segment import process_scan
    from app.core.style_store import save_style
    return save_style(process_scan(fake_scans, "pytest style"))
