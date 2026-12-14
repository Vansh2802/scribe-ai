"""Generation endpoints: text -> handwritten PNG / ZIP / PDF."""
import base64
import io
import zipfile

from fastapi import APIRouter, Depends, HTTPException
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response
from PIL import Image

from app import config
from app.api.auth import current_user
from app.core import db, style_store
from app.core.render import render_text
from app.models.schemas import GenerateRequest, PagePreviews

router = APIRouter()


def _load_or_404(style_id: str, user: dict) -> style_store.StyleProfile:
    """Load a style the user owns; 404 if missing or someone else's."""
    if not db.owns_style(str(user["_id"]), style_id):
        raise HTTPException(404, f"Style '{style_id}' not found")
    try:
        return style_store.load_style(style_id)
    except (FileNotFoundError, ValueError):
        raise HTTPException(404, f"Style '{style_id}' not found")


def _png_bytes(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, "PNG", optimize=False)
    return buf.getvalue()


def _jpg_bytes(img: Image.Image) -> bytes:
    """JPEG: what a phone photo is saved as (and much smaller than PNG)."""
    buf = io.BytesIO()
    img.convert("RGB").save(buf, "JPEG", quality=config.PHOTO_JPEG_QUALITY)
    return buf.getvalue()


def _build_output(req: GenerateRequest, style: style_store.StyleProfile) -> tuple[bytes, str, str]:
    """Render and encode. Returns (body, media type, filename). Runs in a thread."""
    pages = render_text(req.text, style, req.options, dpi=config.RENDER_DPI)
    if req.format == "pdf":
        buf = io.BytesIO()
        pages[0].save(buf, "PDF", save_all=True, append_images=pages[1:], resolution=config.RENDER_DPI)
        return buf.getvalue(), "application/pdf", "handwriting.pdf"
    # png / jpg: one image, or a ZIP with one image per page.
    encode, ext, media = ((_png_bytes, "png", "image/png") if req.format == "png"
                          else (_jpg_bytes, "jpg", "image/jpeg"))
    if len(pages) == 1:
        return encode(pages[0]), media, f"handwriting.{ext}"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for i, p in enumerate(pages, 1):
            z.writestr(f"page_{i}.{ext}", encode(p))
    return buf.getvalue(), "application/zip", "handwriting.zip"


@router.post("/generate", responses={200: {"content": {
    "image/png": {}, "image/jpeg": {}, "application/pdf": {}, "application/zip": {}}}})
async def generate(req: GenerateRequest, user: dict = Depends(current_user)) -> Response:
    """Render text. png/jpg: 1 page -> image, more pages -> ZIP of images. pdf -> PDF."""
    style = await run_in_threadpool(_load_or_404, req.style_id, user)
    body, media, filename = await run_in_threadpool(_build_output, req, style)
    return Response(body, media_type=media,
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})


@router.post("/generate/preview", responses={200: {"content": {"image/png": {}}}})
async def preview(req: GenerateRequest, user: dict = Depends(current_user)) -> Response:
    """Fast low-resolution preview of the first page only (PNG)."""
    style = await run_in_threadpool(_load_or_404, req.style_id, user)
    pages = await run_in_threadpool(render_text, req.text, style, req.options, config.PREVIEW_DPI)
    return Response(_png_bytes(pages[0]), media_type="image/png")


def _jpeg_data_url(img: Image.Image) -> str:
    buf = io.BytesIO()
    img.convert("RGB").save(buf, "JPEG", quality=config.PREVIEW_JPEG_QUALITY)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


@router.post("/generate/pages", response_model=PagePreviews)
async def preview_pages(req: GenerateRequest, user: dict = Depends(current_user)) -> PagePreviews:
    """Low-resolution preview of EVERY page (for checking a whole assignment before export)."""
    style = await run_in_threadpool(_load_or_404, req.style_id, user)
    pages = await run_in_threadpool(render_text, req.text, style, req.options, config.PREVIEW_DPI)
    return PagePreviews(pages=[await run_in_threadpool(_jpeg_data_url, p) for p in pages])
