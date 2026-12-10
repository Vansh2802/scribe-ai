"""Style endpoints: upload scans, list, inspect, delete."""
import logging

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse

from app import config
from app.core import style_store
from app.core.segment import MarkerNotFoundError, process_scan
from app.models.schemas import StyleCreated, StyleDetail, StyleSummary

router = APIRouter()
log = logging.getLogger(__name__)


def _meta_or_404(style_id: str) -> dict:
    try:
        return style_store.load_meta(style_id)
    except (FileNotFoundError, ValueError):
        raise HTTPException(404, f"Style '{style_id}' not found")


async def _read_upload(f: UploadFile) -> bytes:
    """Validate type + size of one uploaded image and return its bytes."""
    if f.content_type not in config.ALLOWED_IMAGE_TYPES:
        raise HTTPException(400, f"{f.filename}: only JPG or PNG images are accepted "
                                 f"(got {f.content_type}).")
    data = await f.read(config.MAX_UPLOAD_BYTES + 1)
    if len(data) > config.MAX_UPLOAD_BYTES:
        raise HTTPException(400, f"{f.filename}: file larger than "
                                 f"{config.MAX_UPLOAD_BYTES // (1024 * 1024)} MB.")
    if not data:
        raise HTTPException(400, f"{f.filename}: file is empty.")
    return data


@router.post("/styles", response_model=StyleCreated, status_code=201)
async def create_style(files: list[UploadFile] = File(..., description="1-3 scanned pages"),
                       name: str = Form(..., min_length=1, max_length=100)) -> StyleCreated:
    """Upload scanned template pages; segments them and saves a new style."""
    if not 1 <= len(files) <= config.MAX_UPLOAD_FILES:
        raise HTTPException(400, f"Upload between 1 and {config.MAX_UPLOAD_FILES} images.")
    images = [await _read_upload(f) for f in files]
    try:
        profile = await run_in_threadpool(process_scan, images, name)
    except MarkerNotFoundError as e:
        raise HTTPException(400, str(e))
    except ValueError as e:  # e.g. undecodable image
        raise HTTPException(400, str(e))
    if not profile.glyphs:
        raise HTTPException(400, "No handwriting found in the boxes. Did you upload a filled-in sheet?")
    profile = await run_in_threadpool(style_store.save_style, profile)
    log.info("Created style %s with %d glyphs", profile.style_id, len(profile.glyphs))
    return StyleCreated(style_id=profile.style_id, name=profile.name, glyph_count=len(profile.glyphs),
                        missing_chars=profile.missing_chars, warnings=profile.warnings)


@router.get("/styles", response_model=list[StyleSummary])
def list_styles() -> list[StyleSummary]:
    """All saved styles, newest first."""
    return [StyleSummary(**s) for s in style_store.list_styles()]


@router.get("/styles/{style_id}", response_model=StyleDetail)
def get_style(style_id: str) -> StyleDetail:
    """Metadata of one style including its glyph list."""
    return StyleDetail(**_meta_or_404(style_id))


@router.get("/styles/{style_id}/glyphs/{file}", response_class=FileResponse)
def get_glyph(style_id: str, file: str) -> FileResponse:
    """Serve one glyph PNG (for previews)."""
    meta = _meta_or_404(style_id)
    if file not in {g["file"] for g in meta["glyphs"]}:  # also blocks path tricks like ../
        raise HTTPException(404, f"Glyph '{file}' not found in style '{style_id}'")
    return FileResponse(style_store.style_dir(style_id) / "glyphs" / file, media_type="image/png")


@router.delete("/styles/{style_id}", status_code=204)
def delete_style(style_id: str) -> None:
    """Delete a style and all its glyphs."""
    _meta_or_404(style_id)
    style_store.delete_style(style_id)
