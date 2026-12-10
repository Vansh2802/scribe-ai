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

## Folder map
- `backend/app/config.py`: the single source of truth for all numbers and paths.
- `backend/app/core/`
  - `charset.py`: the character set, Windows-safe names, and `get_layout()`. The
    template and the segmenter both use this layout.
  - `template.py`: the PDF (ReportLab) and the same page as a Pillow image.
  - `segment.py`: turns a scan into a `StyleProfile`.
  - `style_store.py`: the `Glyph`/`StyleProfile` dataclasses and disk I/O under
    `storage/styles/<id>/`.
  - `paper.py`: ruled, plain and grid backgrounds.
  - `render.py`: turns text into page images, plus `save_png` and `save_pdf`.
- `backend/app/api/`: the routers (`templates`, `styles`, `generate`).
  `models/schemas.py` holds the pydantic models.
- `backend/scripts/`: CLIs (`make_template`, `make_fake_scan`, `process_scan`,
  `render_text`).
- `backend/tests/`: pytest. `conftest.py` redirects storage to a temp dir and builds
  fake scans.
- `frontend/`: Vite + React 18, plain JSX (no TypeScript, no UI library).
  - `src/api.js`: every backend call goes through here.
  - `src/App.jsx`: tabs and the shared style list.
  - `src/pages/StylesPage.jsx`: template download, upload, and the style list with
    a glyph grid.
  - `src/pages/WritePage.jsx`: the text box, options, and a live preview (500 ms
    debounce; stale requests are aborted).
  - `vite.config.js`: proxies `/api` to `127.0.0.1:8000`.
  - Defaults in `WritePage.jsx` must mirror `config.py`.

## How to run (PowerShell, from backend\)
```
py -3.11 -m venv .venv ; .\.venv\Scripts\Activate.ps1 ; pip install -r requirements.txt
python scripts\make_template.py
python scripts\make_fake_scan.py
python scripts\process_scan.py <scans...> --name test --debug
python scripts\render_text.py --style <id> --text "..." --out storage\outputs\
uvicorn app.main:app --reload        # docs at /docs
python -m pytest -q
```
Frontend (from frontend\): `npm install`, then `npm run dev` (http://localhost:5173).
`npm run build` checks that it compiles.

## Conventions
- Use type hints everywhere and write docstrings on public functions.
- All magic numbers go in `config.py`.
- Use `pathlib`, never string paths. Glyph filenames come from `charset.safe_name`
  (`lower_a`/`upper_A`), because Windows filenames are case-insensitive.
- Run CPU-heavy work in API handlers through `run_in_threadpool`.
- Do not add a database or auth yet.
- If you change the template geometry, also bump `SHEET_ID`, because old scans will
  no longer match the layout.

## Roadmap
- **Week 3 (done):** React frontend with upload, a text box, an options panel and a
  live preview.
- **Later:** MongoDB plus user accounts, so styles belong to users.
- **Later:** an ML-based style model (connected cursive and ligatures, learned
  stroke variation).
