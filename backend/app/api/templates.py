"""Template download endpoints: the letter template and the word sheet."""
from fastapi import APIRouter
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse

from app import config
from app.core.template import build_template_pdf, build_word_sheet_pdf

router = APIRouter()


@router.get("/template", response_class=FileResponse)
async def get_template() -> FileResponse:
    """Download the printable template PDF (generated once, then cached on disk)."""
    path = config.TEMPLATE_PDF_PATH
    if not path.exists():
        await run_in_threadpool(build_template_pdf, path)
    return FileResponse(path, media_type="application/pdf", filename="writelike_template.pdf")


@router.get("/template/words", response_class=FileResponse)
async def get_word_sheet() -> FileResponse:
    """Download the printable word sheet PDF (common words, written whole)."""
    path = config.WORD_SHEET_PDF_PATH
    if not path.exists():
        await run_in_threadpool(build_word_sheet_pdf, path)
    return FileResponse(path, media_type="application/pdf", filename="writelike_word_sheet.pdf")
