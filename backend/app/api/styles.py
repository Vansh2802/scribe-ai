"""Style endpoints.

A style can be built in any order:
  * POST /styles                  template scans  -> new style with letter shapes
  * POST /styles/samples          free pages      -> new style with learned habits
  * POST /styles/{id}/template    add/replace letter shapes and/or whole words
                                  (letter template and word sheet pages, any mix)
  * POST /styles/{id}/extra-sheet pick an assignment's subject words for one
                                  extra page; GET downloads that page as PDF
  * POST /styles/{id}/samples     (re)learn habits for an existing style
  * POST /styles/{id}/train       train the AI letter model (runs in background)

Every endpoint needs a logged-in user, and a user only ever sees their own
styles: someone else's style id answers 404, exactly like a missing one.
"""
import logging
import threading

import cv2
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, Response

from app import config
from app.api.auth import current_user
from app.core import db, glyph_model, style_store
from app.core.assignment import subject_words
from app.core.charset import fit_extra_words
from app.core.images import load_pages
from app.core.learn import learn_habits
from app.core.segment import MarkerNotFoundError, process_scan
from app.core.template import build_extra_sheet_pdf
from app.models.schemas import (ExtraSheetInfo, ExtraSheetRequest, StyleCreated, StyleDetail, StyleSummary,
                                TrainStarted)

router = APIRouter()
log = logging.getLogger(__name__)

_training: set[str] = set()  # style ids being trained right now (this process)
_training_lock = threading.Lock()


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
def _meta_or_404(style_id: str, user: dict) -> dict:
    """meta.json of a style the user owns; 404 if missing or someone else's."""
    if not db.owns_style(str(user["_id"]), style_id):
        raise HTTPException(404, f"Style '{style_id}' not found")
    try:
        meta = style_store.load_meta(style_id)
    except (FileNotFoundError, ValueError):
        raise HTTPException(404, f"Style '{style_id}' not found")
    # A "training" status left behind by a server restart is not really running.
    if meta.get("model_status") == "training" and style_id not in _training:
        meta = style_store.update_meta(style_id, model_status="failed",
                                       model_error="Training was interrupted (server restarted). Train again.")
    return meta


async def _read_uploads(files: list[UploadFile], max_files: int) -> list[bytes]:
    """Validate count, type and size of uploads and return their bytes."""
    if not 1 <= len(files) <= max_files:
        raise HTTPException(400, f"Upload between 1 and {max_files} files.")
    out = []
    for f in files:
        if f.content_type not in config.ALLOWED_IMAGE_TYPES:
            raise HTTPException(400, f"{f.filename}: only JPG, PNG or PDF files are accepted "
                                     f"(got {f.content_type}).")
        data = await f.read(config.MAX_UPLOAD_BYTES + 1)
        if len(data) > config.MAX_UPLOAD_BYTES:
            raise HTTPException(400, f"{f.filename}: file larger than "
                                     f"{config.MAX_UPLOAD_BYTES // (1024 * 1024)} MB.")
        if not data:
            raise HTTPException(400, f"{f.filename}: file is empty.")
        out.append(data)
    return out


def _segment(images: list[bytes], name: str, extra_words: list[str] | None = None) -> style_store.StyleProfile:
    """Run template segmentation, turning its errors into HTTP 400s."""
    try:
        profile = process_scan(images, name, extra_words=extra_words)
    except (MarkerNotFoundError, ValueError) as e:
        raise HTTPException(400, str(e))
    if not profile.glyphs and not profile.words:
        raise HTTPException(400, "No handwriting found in the boxes. Did you upload a filled-in template "
                                 "or word sheet?")
    return profile


def _learn(images: list[bytes], style_id: str) -> dict:
    """Learn habits from free pages; saves debug overlays into the style folder."""
    try:
        pages = [p for data in images for p in load_pages(data)]
    except ValueError as e:
        raise HTTPException(400, str(e))
    report, debug = learn_habits(pages)
    folder = style_store.style_dir(style_id)
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob("samples_debug_*.jpg"):
        old.unlink()
    for i, img in enumerate(debug, 1):
        small = cv2.resize(img, None, fx=0.6, fy=0.6, interpolation=cv2.INTER_AREA)
        cv2.imwrite(str(folder / f"samples_debug_{i}.jpg"), small, [cv2.IMWRITE_JPEG_QUALITY, 80])
    return report.to_dict()


def _created(profile: style_store.StyleProfile) -> StyleCreated:
    """Response body for a style that was just created or updated."""
    return StyleCreated(style_id=profile.style_id, name=profile.name, glyph_count=len(profile.glyphs),
                        missing_chars=profile.missing_chars, warnings=profile.warnings,
                        habit_report=profile.habit_report, word_count=len(profile.words))


# ---------------------------------------------------------------------------
# create / update
# ---------------------------------------------------------------------------
@router.post("/styles", response_model=StyleCreated, status_code=201)
async def create_style(files: list[UploadFile] = File(..., description="template / word sheet scans (JPG/PNG/PDF)"),
                       name: str = Form(..., min_length=1, max_length=100),
                       user: dict = Depends(current_user)) -> StyleCreated:
    """Upload filled-in template and/or word sheet pages; segments them and saves a new style."""
    images = await _read_uploads(files, config.MAX_UPLOAD_FILES)
    profile = await run_in_threadpool(_segment, images, name)
    profile = await run_in_threadpool(style_store.save_style, profile)
    await run_in_threadpool(db.add_style, profile.style_id, str(user["_id"]), profile.name)
    log.info("Created style %s with %d glyphs", profile.style_id, len(profile.glyphs))
    return _created(profile)


@router.post("/styles/samples", response_model=StyleCreated, status_code=201)
async def create_style_from_samples(
        files: list[UploadFile] = File(..., description="pages of your normal handwriting (JPG/PNG/PDF)"),
        name: str = Form(..., min_length=1, max_length=100),
        user: dict = Depends(current_user)) -> StyleCreated:
    """New style from free handwriting pages: learns habits only (no letter shapes yet)."""
    images = await _read_uploads(files, config.MAX_SAMPLE_FILES)
    profile = style_store.StyleProfile(name=name, glyphs=[], missing_chars=[], style_id=style_store.new_style_id())
    profile.habit_report = await run_in_threadpool(_learn, images, profile.style_id)
    profile.habits = profile.habit_report["habits"]
    profile.warnings = profile.habit_report["notes"]
    profile = await run_in_threadpool(style_store.save_style, profile)
    await run_in_threadpool(db.add_style, profile.style_id, str(user["_id"]), profile.name)
    return _created(profile)


@router.post("/styles/{style_id}/samples", response_model=StyleCreated)
async def add_samples(style_id: str,
                      files: list[UploadFile] = File(..., description="pages of your normal handwriting"),
                      user: dict = Depends(current_user)) -> StyleCreated:
    """(Re)learn habits for an existing style from free handwriting pages."""
    await run_in_threadpool(_meta_or_404, style_id, user)
    images = await _read_uploads(files, config.MAX_SAMPLE_FILES)
    report = await run_in_threadpool(_learn, images, style_id)
    profile = await run_in_threadpool(style_store.load_style, style_id)
    profile.habits, profile.habit_report = report["habits"], report
    profile = await run_in_threadpool(style_store.save_style, profile)
    return _created(profile)


@router.post("/styles/{style_id}/template", response_model=StyleCreated)
async def add_template(style_id: str,
                       files: list[UploadFile] = File(..., description="template / word sheet scans"),
                       user: dict = Depends(current_user)) -> StyleCreated:
    """Add (or replace) the letter shapes and/or whole words of an existing style.

    Only what was uploaded is replaced: word pages alone keep the letters,
    letter pages alone keep the words, and an uploaded word replaces only the
    old copies of that same word (so the assignment word page adds to the word
    sheet). Learned habits are kept.
    """
    meta = await run_in_threadpool(_meta_or_404, style_id, user)
    images = await _read_uploads(files, config.MAX_UPLOAD_FILES)
    new = await run_in_threadpool(_segment, images, meta["name"], meta.get("extra_words"))
    profile = await run_in_threadpool(style_store.load_style, style_id)
    if new.words:
        replaced = {w.char for w in new.words}
        profile.words = [w for w in profile.words if w.char not in replaced] + new.words
    if new.glyphs:
        profile.glyphs, profile.missing_chars, profile.warnings = new.glyphs, new.missing_chars, new.warnings
    profile = await run_in_threadpool(style_store.save_style, profile)
    if new.glyphs:  # new letters make an old AI model out of date
        style_store.model_path(style_id).unlink(missing_ok=True)
        style_store.update_meta(style_id, model_status="none", model_info=None, model_progress=None)
    return _created(profile)


@router.post("/styles/{style_id}/extra-sheet", response_model=ExtraSheetInfo)
def make_extra_sheet(style_id: str, body: ExtraSheetRequest, user: dict = Depends(current_user)) -> ExtraSheetInfo:
    """Pick the assignment's subject words for one extra page and remember them
    with the style, so the filled-in page can be read back later."""
    _meta_or_404(style_id, user)
    found = subject_words(body.text)
    words = fit_extra_words(found)
    if not words:
        raise HTTPException(400, "This assignment has no long words used more than once that aren't on the "
                                 "word sheet already, so an extra page wouldn't help.")
    style_store.update_meta(style_id, extra_words=words)
    return ExtraSheetInfo(words=words, left_out=len(found) - len(words))


@router.get("/styles/{style_id}/extra-sheet")
def get_extra_sheet(style_id: str, user: dict = Depends(current_user)) -> Response:
    """Download the assignment word page made last for this style."""
    meta = _meta_or_404(style_id, user)
    if not meta.get("extra_words"):
        raise HTTPException(404, "No assignment word page yet: make one from the Convert tab first.")
    return Response(build_extra_sheet_pdf(meta["extra_words"]), media_type="application/pdf",
                    headers={"Content-Disposition": 'attachment; filename="writelike_assignment_words.pdf"'})


# ---------------------------------------------------------------------------
# AI model training (background thread)
# ---------------------------------------------------------------------------
def _train_job(style_id: str) -> None:
    """Runs in a background thread: train, save, update meta.json."""
    try:
        style = style_store.load_style(style_id)

        def progress(epoch: int, total: int, loss: float) -> None:
            style_store.update_meta(style_id, model_progress={"epoch": epoch, "total": total,
                                                              "loss": round(loss, 1)})

        tmp = style_store.model_path(style_id).with_suffix(".tmp")
        info = glyph_model.train(style, tmp, progress=progress)
        tmp.replace(style_store.model_path(style_id))
        style_store.update_meta(style_id, model_status="ready", model_info=info, model_error=None)
    except Exception as e:  # noqa: BLE001 - report any failure to the UI
        log.exception("Training failed for %s", style_id)
        try:
            style_store.update_meta(style_id, model_status="failed", model_error=str(e))
        except FileNotFoundError:
            pass  # style was deleted while training
    finally:
        with _training_lock:
            _training.discard(style_id)


@router.post("/styles/{style_id}/train", response_model=TrainStarted, status_code=202)
def train_model(style_id: str, user: dict = Depends(current_user)) -> TrainStarted:
    """Start training the AI letter model. Poll GET /styles/{id} for progress."""
    meta = _meta_or_404(style_id, user)
    if not glyph_model.torch_available():
        raise HTTPException(400, "PyTorch is not installed on the server, so the AI model is unavailable.")
    if meta["glyph_count"] == 0:
        raise HTTPException(400, "Upload the filled-in template first: the AI model learns from your letters.")
    with _training_lock:
        if style_id in _training:
            raise HTTPException(409, "This style is already being trained.")
        _training.add(style_id)
    style_store.update_meta(style_id, model_status="training", model_error=None,
                            model_progress={"epoch": 0, "total": config.GLYPH_TRAIN_EPOCHS, "loss": None})
    threading.Thread(target=_train_job, args=(style_id,), daemon=True).start()
    return TrainStarted(style_id=style_id, model_status="training",
                        message="Training started. It takes a few minutes on a laptop CPU.")


# ---------------------------------------------------------------------------
# read / delete
# ---------------------------------------------------------------------------
@router.get("/styles", response_model=list[StyleSummary])
def list_styles(user: dict = Depends(current_user)) -> list[StyleSummary]:
    """The logged-in user's styles, newest first."""
    mine = set(db.style_ids_of(str(user["_id"])))
    return [StyleSummary(**s) for s in style_store.list_styles(only=mine)]


@router.get("/styles/{style_id}", response_model=StyleDetail)
def get_style(style_id: str, user: dict = Depends(current_user)) -> StyleDetail:
    """Metadata of one style: glyphs, learned habits, AI model status."""
    meta = _meta_or_404(style_id, user)
    debug = sorted(p.name for p in style_store.style_dir(style_id).glob("samples_debug_*.jpg"))
    return StyleDetail(**{**meta, "has_habits": bool(meta.get("habits")), "debug_images": debug})


@router.get("/styles/{style_id}/glyphs/{file}", response_class=FileResponse)
def get_glyph(style_id: str, file: str, user: dict = Depends(current_user)) -> FileResponse:
    """Serve one glyph PNG (for previews)."""
    meta = _meta_or_404(style_id, user)
    if file not in {g["file"] for g in meta["glyphs"]}:  # also blocks path tricks like ../
        raise HTTPException(404, f"Glyph '{file}' not found in style '{style_id}'")
    return FileResponse(style_store.style_dir(style_id) / "glyphs" / file, media_type="image/png")


@router.get("/styles/{style_id}/words/{file}", response_class=FileResponse)
def get_word(style_id: str, file: str, user: dict = Depends(current_user)) -> FileResponse:
    """Serve one whole-word PNG from the word sheet (for previews)."""
    meta = _meta_or_404(style_id, user)
    if file not in {w["file"] for w in meta.get("words", [])}:  # also blocks path tricks like ../
        raise HTTPException(404, f"Word '{file}' not found in style '{style_id}'")
    return FileResponse(style_store.style_dir(style_id) / "words" / file, media_type="image/png")


@router.get("/styles/{style_id}/debug/{file}", response_class=FileResponse)
def get_debug_image(style_id: str, file: str, user: dict = Depends(current_user)) -> FileResponse:
    """Serve a 'what was detected' overlay from habit learning."""
    _meta_or_404(style_id, user)
    names = {p.name for p in style_store.style_dir(style_id).glob("samples_debug_*.jpg")}
    if file not in names:
        raise HTTPException(404, f"Debug image '{file}' not found")
    return FileResponse(style_store.style_dir(style_id) / file, media_type="image/jpeg")


@router.delete("/styles/{style_id}", status_code=204)
def delete_style(style_id: str, user: dict = Depends(current_user)) -> None:
    """Delete a style and everything in it."""
    _meta_or_404(style_id, user)
    if style_id in _training:
        raise HTTPException(409, "This style is being trained; try again when training finishes.")
    style_store.delete_style(style_id)
    db.remove_style(style_id)
