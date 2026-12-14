# WriteLike AI

Generate typed text in **your own handwriting**. Print a template sheet, write each
character three times, scan or photograph it, and the backend turns your letters into
a style. You can then render any text onto ruled notebook paper.

Status: Weeks 1–3 are done, plus the hybrid style: habits learned from your
own notes, letter shapes from the template, and an AI letter model. Users log
in with email and password, and each person only sees their own styles
(stored in MongoDB).

## Make it write like you (3 steps)
1. **My handwriting → From my notes:** upload PDFs or photos of pages you've
   already written. The app learns your slant, spacing, size changes, wobble and
   how often you cross words out. Open **Details** to see what it detected.
2. **+ Template:** download the template, fill it in, and upload it to the
   *same* style. This gives your real letter shapes.
3. **Train AI** (takes a few minutes on a laptop): a small neural network learns
   your letters and draws new variants of them, so long assignments don't repeat.

Then on **Write**, paste your assignment (up to 20,000 characters) and download
a PDF. Toggles let you switch habits, mistakes and AI variants on or off.
**Join letters (experimental)** links neighbouring lowercase letters with short
pen strokes in your ink and pen width, so words look written in one go. It is a
geometric prototype: the letters themselves don't change shape the way real
cursive does. From the command line, add `--joined` to `scripts\render_text.py`.

## Quick start (one command)

From the project root (`D:\Ai Handwriter`), after the backend venv is set up:
```powershell
npm run setup    # first time only: installs root + frontend packages
npm run dev      # starts backend (8000) and frontend (5173) together
```
`npm test` runs the backend tests.

## Quick start (two terminals)

```powershell
# Terminal 1 — backend (from backend\, venv active)
uvicorn app.main:app --reload
```
```powershell
# Terminal 2 — frontend (from frontend\)
npm install      # first time only
npm run dev
```
Then open http://localhost:5173. The Vite dev server forwards `/api/*` to the
backend on port 8000.

The frontend has two tabs:
- **My handwriting:** download the template, upload your filled-in pages, see the
  report (glyph count, missing characters, warnings), browse glyphs, and delete styles.
- **Write:** pick a style, type text, change options (paper, messiness, size,
  spacing, margin, ink colour, variation seed), watch the live preview, and
  download a PDF or PNG.

## Setup (Windows, PowerShell)

Install [MongoDB Community Server](https://www.mongodb.com/try/download/community)
and leave its Windows service running (it listens on `localhost:27017`).

```powershell
cd "D:\Ai Handwriter\backend"
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1      # if blocked: Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
pip install -r requirements.txt
```

All commands below run from `backend\` with the venv activated.

Optional environment variables:

| Variable | Default | Purpose |
|---|---|---|
| `WRITELIKE_SECRET` | a dev-only value | signs login tokens. Set a long random value before going online. |
| `WRITELIKE_MONGO_URL` | `mongodb://localhost:27017` | where MongoDB is |
| `WRITELIKE_DB` | `writelike` | database name |
| `WRITELIKE_COOKIE_SECURE` | off | set to `1` when the site is served over HTTPS |

### Styles from before accounts
Styles that were created before accounts existed, or with
`scripts\process_scan.py`, have no owner yet. Create your account in the app,
then run:
```powershell
python scripts\claim_styles.py --email you@example.com
```

## Command-line pipeline

```powershell
python scripts\make_template.py                 # -> storage\template.pdf (3 pages)
python scripts\make_fake_scan.py                # -> storage\fake_scans\*.png (synthetic test photos)
python scripts\process_scan.py storage\fake_scans\fake_scan_page1.png storage\fake_scans\fake_scan_page2.png storage\fake_scans\fake_scan_page3.png --name test --debug
python scripts\render_text.py --style <style_id> --text "The quick brown fox jumps over the lazy dog. 1234567890" --out storage\outputs\
```

`--debug` writes `storage\outputs\debug\debug_pageN.png`. These images show the deskewed
page with the marker positions (red circles), each box crop (green if ink was found, red
if it was empty), and the baseline (orange).

## API server

```powershell
uvicorn app.main:app --reload
```

Interactive docs are at http://127.0.0.1:8000/docs.

| Method | Path | Purpose |
|---|---|---|
| GET | /api/health | liveness check (public) |
| GET | /api/template | download the template PDF (public) |
| POST | /api/auth/register | `{email, password}` creates an account and logs in |
| POST | /api/auth/login | `{email, password}` sets the login cookie and returns a token |
| POST | /api/auth/logout | clears the login cookie |
| GET | /api/auth/me | the logged-in user |
| POST | /api/styles | multipart `files` (1–3 JPG/PNG, max 15 MB each) and `name` |
| GET | /api/styles | list styles |
| GET | /api/styles/{id} | style metadata and glyph list |
| GET | /api/styles/{id}/glyphs/{file} | glyph PNG |
| DELETE | /api/styles/{id} | delete a style |
| POST | /api/generate | `{style_id, text, options, format}` returns a PNG, a ZIP (multi-page) or a PDF |
| POST | /api/generate/preview | low-res PNG of the first page only |

Every endpoint except health, template and auth needs a login: either the
cookie, or the header `Authorization: Bearer <access_token>` (use the
**Authorize** button in `/docs`). Another user's style returns 404.

## Tests

```powershell
python -m pytest -q
```

Tests use a temporary storage folder, synthetic scans and an in-memory fake
MongoDB (mongomock), so no real files or databases are touched.
