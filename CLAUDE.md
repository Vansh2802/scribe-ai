# WriteLike AI — project context

A web app that generates text in the user's own handwriting. This is a final-year
student project, so the code must be simple and explainable in a viva. Prefer
clarity over cleverness.

## Phase 1 approach (glyph-based, no ML)
1. The app prints an A4 template (3 pages for 77 characters × 3 boxes). Each page has
   4 black corner markers and binary page-code squares at the top centre.
2. The user handwrites each character on the dotted baseline and then scans or
   photographs the sheet.
3. `segment.py` finds the markers, perspective-warps the page to a canonical 300 DPI
   page, crops every box using the shared layout, and extracts an RGBA glyph. The
   alpha comes from ink darkness and the pen colour is kept. It also records
   `baseline_offset`, the distance in px from the top of the glyph to the baseline.
4. `render.py` lays out text on paper using those glyphs and adds jitter so the
   result looks natural.

## Hybrid style (four layers, can be added in any order)
1. **Habits from free pages** (`core/learn.py`): any PDF/photo of the user's normal
   writing. Ink mask: divide the photo by its own paper colour (a morphological
   closing), which removes shadows and warm light. Ink is then whatever is clearly
   darker than the paper. Long straight lines (ruled lines, margins), red marks
   and anything off the page are dropped. Then: word blobs via horizontal
   dilation, line grouping, and robust medians of slant (deslant search),
   word/letter gap, size variation (each word against its own line), baseline
   wobble, line tilt (long lines only, minus each page's own lean), cross-out
   rate, pen colour (snapped to blue/black/red/green, because photos wash
   colours out), size on ruled paper (x-height / rule gap) and how often an
   empty ruled line is left (between points). No OCR: only geometry. Debug overlays are saved per style.
   Tested on real WhatsApp photos of ruled notebook pages.
2. **Letter shapes from the template** (as above).
3. **Whole words from the word sheet** (`charset.WORDS`, `get_word_layout()`):
   ~95 common words (the 20 most frequent 3 times each) on 3 extra pages. Same
   frame as the template; word pages are numbered after the letter pages
   (page codes 4..6), so the uploads can be mixed in any order. Each box holds a
   word instead of a letter (`segment.py` reuses `extract_glyph`). All words are
   scaled by ONE factor so their median x-height is `WORD_BANK_X_HEIGHT`.
   `render.py` pastes a word from the sheet whole (capital must match; all-caps
   and words with digits are always built from letters) and sizes it to the
   letters' real x-height; other words are built letter by letter.
   **Assignment word page** (optional, per assignment): `assignment.subject_words()`
   picks the assignment's own long words used at least twice and not on the
   word sheet (most letters saved first); `charset.get_extra_layout()` puts
   them on ONE page with the last page code (7). The list is stored in the
   style's meta.json (`extra_words`), because the segmenter needs it to know
   which word is in which box, so the filled page must go back to the same
   style before another one is made. An uploaded word replaces only the old
   copies of that same word, so these add to the word sheet. A local
   handwriting reader (TrOCR) to cut words out of the notes was tried and dropped:
   on phone photos of cursive it confidently misread words (docker -> "decline").
4. **AI letter model** (`core/glyph_model.py`): a conditional VAE (PyTorch, CPU)
   trained on the template glyphs with augmentation. It generates new variants
   from a real sample's latent code plus noise. Training runs in a background
   thread (`POST /styles/{id}/train`); progress is stored in meta.json.
- `render.py` applies the habits as ratios of x-height. Every copy of a letter is
  bent slightly (smooth random warp), made a bit wider/narrower and lighter/darker,
  so no two letters are identical. `font_size=None` means "as big as you write
  on ruled paper". Template glyphs get the snapped pen colour (lamp light removed). Slant is applied as
  (learned − template slant) so letters aren't leaned twice. Mistakes are typos
  struck through at the learned rate, capped by `MISTAKE_RATE_CAP`.
- Limits to be honest about: real joined cursive is not reproduced. Letters are
  placed individually, and the optional `joined` mode only draws connector
  strokes between them, so letter shapes don't change with their neighbours.
  Cross-out detection is also heuristic.

## Folder map
- `backend/app/config.py`: the single source of truth for all numbers and paths.
  Secrets and the MongoDB address come from env vars (`WRITELIKE_SECRET`,
  `WRITELIKE_MONGO_URL`, `WRITELIKE_DB`, `WRITELIKE_COOKIE_SECURE`).
- `backend/app/core/`
  - `charset.py`: the character set, Windows-safe names, `get_layout()`, and the
    word list with `get_word_layout()`. The template and the segmenter both use
    these layouts.
  - `template.py`: the letter template and the word sheet as PDFs (ReportLab),
    and any page as a Pillow image.
  - `segment.py`: turns scans (letter and/or word pages) into a `StyleProfile`.
  - `style_store.py`: the `Glyph`/`StyleProfile` dataclasses and disk I/O under
    `storage/styles/<id>/`.
  - `paper.py`: ruled, plain and grid backgrounds.
  - `render.py`: turns text into page images, plus `save_png` and `save_pdf`.
  - `images.py`: loads any upload (JPG/PNG/PDF) as page images.
  - `learn.py`: learns habits from free handwriting pages.
  - `assignment.py`: reads the text out of an assignment (PDF via PyMuPDF, .docx
    straight from its XML, .txt). PDF lines are joined back into paragraphs
    (short line or bigger gap = paragraph end). No OCR, so photos of typed pages
    are refused with a message.
  - `glyph_model.py`: the CVAE letter model (training and generation).
  - `photo.py`: the "phone photo" look (`look="photo"`): page on a desk,
    slight perspective, uneven light, colour cast, paper texture, noise, JPEG.
  - `joins.py`: joined writing, a CPU prototype that uses geometry only. It finds
    each lowercase letter's exit point (right edge) and entry point (left edge)
    inside the x-height band, then draws a quadratic Bezier pen stroke between
    them. The pen width is measured from the user's letters with a distance
    transform. `render.py` applies it when the option `joined` is on (off by
    default).
  - `db.py`: MongoDB (pymongo). `users` (email, bcrypt hash) and `styles`
    (`_id` = style_id, `owner_id`). Only ownership lives in Mongo; glyphs, meta.json
    and the model stay on disk.
  - `security.py`: bcrypt password hashing and JWT create/read.
- `backend/app/api/`: the routers (`auth`, `templates`, `styles`, `generate`, `convert`).
  `styles` also has `POST/GET /styles/{id}/extra-sheet` (the assignment word page).
  `convert` has `POST /convert/extract`; `generate` also has `POST /generate/pages`
  (every page as a small JPEG, for the Convert preview).
  `auth.current_user` is the dependency every style/generate endpoint uses. It
  reads the JWT from a `Bearer` header or from the httpOnly cookie. Someone
  else's style answers 404, not 403.
  `models/schemas.py` holds the pydantic models.
- `backend/scripts/`: CLIs (`make_template`, `make_fake_scan`, `process_scan`,
  `render_text`, `claim_styles`). `claim_styles` gives styles that have no owner
  (old ones, or ones made with `process_scan`) to an account.
- `backend/tests/`: pytest. `conftest.py` redirects storage to a temp dir, swaps
  MongoDB for mongomock, and builds fake scans.
- `frontend/`: Vite + React 18, plain JSX (no TypeScript, no UI library).
  - `src/api.js`: every backend call goes through here.
  - `src/App.jsx`: login gate, tabs and the shared style list. `api.js` fires
    `LOGGED_OUT_EVENT` on any 401, which sends the user back to the login screen.
  - `src/pages/LoginPage.jsx`: log in / create account.
  - `src/pages/StylesPage.jsx`: template download, upload, and the style list with
    a glyph grid.
  - `src/pages/ConvertPage.jsx` (default tab): 1) at least 3 photos of your notes
    or a saved style, 2) the assignment file with its text shown for checking,
    3) convert, preview every page, export PDF.
  - `src/pages/WritePage.jsx`: the text box, options, and a live preview (500 ms
    debounce; stale requests are aborted).
  - `vite.config.js`: proxies `/api` to `127.0.0.1:8000`.
  - Defaults in `WritePage.jsx` must mirror `config.py`.

## How to run (PowerShell, from backend\)
MongoDB must be running locally (Windows service `MongoDB`, port 27017).
```
py -3.11 -m venv .venv ; .\.venv\Scripts\Activate.ps1 ; pip install -r requirements.txt
python scripts\make_template.py      # letter template + word sheet
python scripts\make_fake_scan.py
python scripts\process_scan.py <scans...> --name test --debug
python scripts\render_text.py --style <id> --text "..." --out storage\outputs\
python scripts\claim_styles.py --email <your account>
uvicorn app.main:app --reload        # docs at /docs
python -m pytest -q
```
From the project root, `npm run dev` starts both servers and `npm test` runs pytest.
Frontend (from frontend\): `npm install`, then `npm run dev` (http://localhost:5173).
`npm run build` checks that it compiles.

## Conventions
- Use type hints everywhere and write docstrings on public functions.
- All magic numbers go in `config.py`.
- Use `pathlib`, never string paths. Glyph filenames come from `charset.safe_name`
  (`lower_a`/`upper_A`), because Windows filenames are case-insensitive.
- Run CPU-heavy work in API handlers through `run_in_threadpool`.
- Mongo calls in `async` handlers go through `run_in_threadpool` (pymongo blocks).
- Every new style/generate endpoint must take `user = Depends(current_user)` and
  check ownership (`db.owns_style`) before touching disk.
- If you change the template geometry, also bump `SHEET_ID`, because old scans will
  no longer match the layout.

## Roadmap
- **Week 3 (done):** React frontend with upload, a text box, an options panel and a
  live preview.
- **Done:** habits learned from free pages, and the CVAE letter model.
- **Done:** MongoDB plus user accounts (email + password, JWT in an httpOnly
  cookie), so styles belong to users.
- **Done (prototype):** joined letters, using geometric connectors (`joins.py`).
- **Later:** true joined cursive, where letter shapes change with their
  neighbours. This needs a large generative model trained on a GPU.
