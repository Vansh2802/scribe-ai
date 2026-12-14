"""Convert page: read the text out of an uploaded assignment.

The rest of the conversion reuses existing endpoints:
  * POST /styles/samples      photos of your notes -> your handwriting habits
  * POST /generate/pages      preview of every handwritten page
  * POST /generate            the final PDF
"""
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool

from app import config
from app.api.auth import current_user
from app.core.assignment import AssignmentError, extract_text
from app.models.schemas import AssignmentText

router = APIRouter()


@router.post("/convert/extract", response_model=AssignmentText)
async def extract(file: UploadFile = File(..., description="The assignment: PDF, Word (.docx) or .txt"),
                  user: dict = Depends(current_user)) -> AssignmentText:
    """Return the assignment's text so the user can check it before converting."""
    data = await file.read(config.MAX_UPLOAD_BYTES + 1)
    if len(data) > config.MAX_UPLOAD_BYTES:
        raise HTTPException(400, f"File larger than {config.MAX_UPLOAD_BYTES // (1024 * 1024)} MB.")
    if not data:
        raise HTTPException(400, "The file is empty.")
    try:
        text, truncated = await run_in_threadpool(extract_text, file.filename or "", data)
    except AssignmentError as e:
        raise HTTPException(400, str(e))
    return AssignmentText(filename=file.filename or "assignment", text=text,
                          chars=len(text), truncated=truncated)
