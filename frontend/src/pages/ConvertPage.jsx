import { useState } from "react";
import {
  TEMPLATE_URL,
  WORD_SHEET_URL,
  addSamples,
  addTemplate,
  createStyle,
  createStyleFromSamples,
  extraSheetUrl,
  extractAssignment,
  generate,
  makeExtraSheet,
  previewPages,
  saveBlob,
} from "../api.js";

// Mirror backend/app/config.py
const MIN_NOTE_PHOTOS = 3; // MIN_NOTE_PHOTOS
const MAX_NOTE_FILES = 10; // MAX_SAMPLE_FILES
const MAX_TEMPLATE_FILES = 6; // MAX_UPLOAD_FILES: 3 letter pages + 3 word pages
const MAX_MB = 15; // MAX_UPLOAD_BYTES
const ASSIGNMENT_ACCEPT = ".pdf,.docx,.txt,.md";

/**
 * Convert an assignment into your handwriting, in three steps:
 *  1. Your handwriting: photos of your notes (habits) + the filled template (letters),
 *     or a saved style.
 *  2. Your assignment: upload the PDF / Word / text file; check the text it found.
 *  3. Convert: see every page, then export a PDF.
 */
export default function ConvertPage({ styles, refresh, selectedId, onSelect }) {
  const [styleId, setStyleId] = useState(""); // chosen in step 1
  const [assignment, setAssignment] = useState(null); // {filename, text, truncated}
  const [text, setText] = useState("");
  const [paper, setPaper] = useState("ruled");
  const [mistakes, setMistakes] = useState(true);
  const [look, setLook] = useState("photo"); // "photo" = like a phone photo of your notebook
  const [seed, setSeed] = useState(() => Math.floor(Math.random() * 1e6));
  const [pages, setPages] = useState([]);
  const [convertedKey, setConvertedKey] = useState(""); // what the preview was made from
  const [busy, setBusy] = useState(""); // "convert" | "export" | ""
  const [error, setError] = useState("");

  const options = { paper, mistakes, seed, look };
  const key = JSON.stringify([styleId, text, options]);
  const stale = pages.length > 0 && key !== convertedKey;
  const style = styles.find((s) => s.style_id === styleId);

  function chooseStyle(id) {
    setStyleId(id);
    onSelect(id); // the Write tab follows along
  }

  async function convert() {
    setBusy("convert");
    setError("");
    try {
      const r = await previewPages({ style_id: styleId, text, options });
      setPages(r.pages);
      setConvertedKey(key);
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy("");
    }
  }

  async function exportAs(format) {
    setBusy("export");
    setError("");
    try {
      const { blob, filename } = await generate({ style_id: styleId, text, options, format });
      const base = (assignment?.filename || "assignment").replace(/\.[^.]+$/, "");
      const ext = filename.split(".").pop(); // pdf, jpg, or zip (several photos)
      saveBlob(blob, `${base} - handwritten.${ext}`);
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy("");
    }
  }

  return (
    <div className="write-layout">
      <div className="stack">
        <HandwritingStep
          styles={styles}
          refresh={refresh}
          styleId={styleId}
          suggestedId={selectedId}
          onChosen={chooseStyle}
        />

        <section className={`card ${styleId ? "" : "locked"}`}>
          <h2>2. Your assignment</h2>
          <AssignmentStep
            disabled={!styleId}
            onLoaded={(a) => {
              setAssignment(a);
              setText(a.text);
              setPages([]);
            }}
          />
          {assignment && (
            <>
              {assignment.truncated && (
                <div className="alert error">This assignment is long, so only the first {assignment.chars} characters were kept.</div>
              )}
              <label className="top-gap">
                Check the text (fix anything before converting)
                <textarea value={text} rows={10} onChange={(e) => setText(e.target.value)} />
              </label>
              <div className="muted right">{text.length} characters</div>
              <ExtraWordsPart styleId={styleId} text={text} refresh={refresh} />
            </>
          )}
        </section>

        <section className={`card ${styleId && text.trim() ? "" : "locked"}`}>
          <h2>3. Convert</h2>
          <div className="segmented">
            {["ruled", "plain", "grid"].map((p) => (
              <button key={p} className={paper === p ? "active" : ""} onClick={() => setPaper(p)}>
                {p}
              </button>
            ))}
          </div>
          <div className="segmented">
            <button className={look === "photo" ? "active" : ""} onClick={() => setLook("photo")}>
              Phone photo
            </button>
            <button className={look === "clean" ? "active" : ""} onClick={() => setLook("clean")}>
              Clean page
            </button>
          </div>
          <label className="check bottom-gap">
            <input type="checkbox" checked={mistakes} onChange={(e) => setMistakes(e.target.checked)} />
            Add my kind of mistakes (crossed-out words)
          </label>
          <div className="row-actions">
            <button className="btn primary" disabled={!styleId || !text.trim() || !!busy} onClick={convert}>
              {busy === "convert" ? "Writing…" : pages.length ? "Convert again" : "Convert to handwriting"}
            </button>
            <button className="btn" disabled={!pages.length || stale || !!busy} onClick={() => exportAs("pdf")}>
              {busy === "export" ? "Exporting…" : "Export PDF"}
            </button>
            <button className="btn" disabled={!pages.length || stale || !!busy} onClick={() => exportAs("jpg")}>
              Export photos
            </button>
            <button className="btn small" disabled={!pages.length || !!busy} onClick={() => setSeed(Math.floor(Math.random() * 1e6))} title="Same text, slightly different handwriting">
              Another look
            </button>
          </div>
          <p className="muted small">
            {style && style.glyph_count === 0
              ? "Your habits (spacing, slant, size, pen colour) come from your notes. For your real letter shapes, also add the filled-in template on the My handwriting tab."
              : "Long assignments take a few seconds per page."}
          </p>
          {error && <div className="alert error">{error}</div>}
        </section>
      </div>

      <section className="card preview-card">
        <div className="preview-head">
          <h2>Preview</h2>
          <span className="muted small">
            {busy === "convert" ? "Writing your pages…" : stale ? "Changed: convert again to update" : pages.length ? `${pages.length} page(s)` : ""}
          </span>
        </div>
        <div className={`preview pages ${busy === "convert" || stale ? "dim" : ""}`}>
          {pages.length ? (
            pages.map((src, i) => (
              <figure key={i}>
                <img src={src} alt={`Handwritten page ${i + 1}`} />
                <figcaption className="muted small">Page {i + 1}</figcaption>
              </figure>
            ))
          ) : (
            <p className="muted">Your handwritten pages will appear here.</p>
          )}
        </div>
      </section>
    </div>
  );
}

/**
 * Step 1: your handwriting, in two parts that go into ONE style:
 *  - notes photos  -> habits (spacing, slant, size, pen colour)
 *  - template      -> your real letter shapes (without it, letters come from a stand-in font)
 * Or reuse a style you already have.
 */
function HandwritingStep({ styles, refresh, styleId, suggestedId, onChosen }) {
  const saved = styles.filter((s) => s.has_habits || s.glyph_count > 0);
  const [mode, setMode] = useState(saved.length ? "saved" : "upload");
  const [pick, setPick] = useState(suggestedId && saved.some((s) => s.style_id === suggestedId) ? suggestedId : saved[0]?.style_id || "");
  const current = styles.find((s) => s.style_id === styleId);
  // The style list can arrive after this step first rendered: fall back to the first saved style.
  const chosen = saved.some((s) => s.style_id === pick) ? pick : saved[0]?.style_id || "";

  return (
    <section className="card">
      <h2>1. Your handwriting {styleId && <span className="badge ok">ready</span>}</h2>
      {saved.length > 0 && (
        <div className="segmented">
          <button className={mode === "upload" ? "active" : ""} onClick={() => setMode("upload")}>
            Upload my writing
          </button>
          <button className={mode === "saved" ? "active" : ""} onClick={() => setMode("saved")}>
            Use a saved style
          </button>
        </div>
      )}

      {mode === "saved" ? (
        <div className="inline-pick">
          <select value={chosen} onChange={(e) => setPick(e.target.value)}>
            {saved.map((s) => (
              <option key={s.style_id} value={s.style_id}>
                {s.name} ({s.glyph_count ? "your letters" : "no letters yet"}
                {s.has_habits ? ", your habits" : ""})
              </option>
            ))}
          </select>
          <button className="btn primary" onClick={() => onChosen(chosen)} disabled={!chosen}>
            {styleId && styleId === chosen ? "Selected ✓" : "Use this"}
          </button>
        </div>
      ) : (
        <>
          <NotesPart styleId={styleId} refresh={refresh} onChosen={onChosen} />
          <LettersPart styleId={styleId} refresh={refresh} onChosen={onChosen} />
        </>
      )}

      {current && current.glyph_count === 0 && (
        <div className="alert warn">
          No letters of yours yet, so the pages use a stand-in font that looks typed. Add your filled-in template
          {mode === "saved" ? " (switch to Upload my writing)" : " above"} to fix that.
        </div>
      )}
    </section>
  );
}

function checkCount(list, min, max, what) {
  const fs = Array.from(list || []);
  const hasPdf = fs.some((f) => f.type === "application/pdf");
  if (fs.length > max) return `Choose at most ${max} files.`;
  if (fs.length < min && !hasPdf) return `Choose at least ${min} ${what} (or one PDF).`;
  const big = fs.find((f) => f.size > MAX_MB * 1024 * 1024);
  if (big) return `${big.name} is larger than ${MAX_MB} MB.`;
  return "";
}

/** Photos of pages you have already written -> your habits. */
function NotesPart({ styleId, refresh, onChosen }) {
  const [files, setFiles] = useState([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [learned, setLearned] = useState(null);

  async function learn() {
    const problem = checkCount(files, MIN_NOTE_PHOTOS, MAX_NOTE_FILES, "photos of full pages of your notes");
    if (problem) return setError(problem);
    setBusy(true);
    setError("");
    try {
      const fs = Array.from(files);
      const r = styleId ? await addSamples(styleId, fs) : await createStyleFromSamples("My handwriting", fs);
      setLearned(r.habit_report);
      await refresh();
      onChosen(r.style_id);
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="part">
      <h3>
        a) Your notes <span className="muted small">(how you write: spacing, slant, size, pen)</span> {learned && "✓"}
      </h3>
      <p className="muted small">
        At least {MIN_NOTE_PHOTOS} photos of full pages you wrote yourself. Take them from straight above in good light.
      </p>
      <div className="inline-pick">
        <input type="file" accept="image/jpeg,image/png,application/pdf" multiple onChange={(e) => setFiles(e.target.files)} />
        <button className="btn primary" disabled={busy || !files.length} onClick={learn}>
          {busy ? "Learning…" : "Learn"}
        </button>
      </div>
      {learned && (
        <div className="alert ok">
          Learned from {learned.words} words on {learned.pages} page(s). Pen:{" "}
          <span className="swatch" style={{ background: `rgb(${learned.ink_rgb.join(",")})` }} /> {learned.pen}.
        </div>
      )}
      {error && <div className="alert error">{error}</div>}
    </div>
  );
}

/** The filled-in template -> your real letter shapes; the word sheet -> whole common words. */
function LettersPart({ styleId, refresh, onChosen }) {
  const [files, setFiles] = useState([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState(null);

  async function read() {
    const problem = checkCount(files, 1, MAX_TEMPLATE_FILES, "page");
    if (problem) return setError(problem);
    setBusy(true);
    setError("");
    try {
      const fs = Array.from(files);
      const r = styleId ? await addTemplate(styleId, fs) : await createStyle("My handwriting", fs);
      setResult(r);
      await refresh();
      onChosen(r.style_id);
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="part">
      <h3>
        b) Your letters and words <span className="muted small">(what your letters look like)</span> {result && "✓"}
      </h3>
      <p className="muted small">
        Once only, about 15 minutes:{" "}
        <a className="btn small" href={TEMPLATE_URL} download>
          Download template
        </a>{" "}
        print the 3 pages, write each character in its boxes with your usual pen, then photograph all 3 pages (the black
        corner squares must be visible).
      </p>
      <p className="muted small">
        Best result, about 10 more minutes:{" "}
        <a className="btn small" href={WORD_SHEET_URL} download>
          Download word sheet
        </a>{" "}
        write the most common words (the, of, and, is …) in your normal writing. They're pasted in whole, so most
        words on the page are exactly as you write them. Add its photos here too, with or without the template.
      </p>
      <div className="inline-pick">
        <input type="file" accept="image/jpeg,image/png,application/pdf" multiple onChange={(e) => setFiles(e.target.files)} />
        <button className="btn primary" disabled={busy || !files.length} onClick={read}>
          {busy ? "Reading your pages…" : "Add pages"}
        </button>
      </div>
      {result && (
        <div className="alert ok">
          {result.glyph_count} letters, {result.word_count} whole words.
          {result.missing_chars.length > 0 && ` Missing: ${result.missing_chars.join(" ")} (these use the stand-in font).`}
        </div>
      )}
      {error && <div className="alert error">{error}</div>}
    </div>
  );
}

/**
 * Optional: one extra page with this assignment's own long, repeated words
 * ("container", "Docker" ...). Written once by hand, they're pasted in whole
 * like the word sheet words. The word list is stored with the style, so the
 * filled page must go back to the same style.
 */
function ExtraWordsPart({ styleId, text, refresh }) {
  const [made, setMade] = useState(null); // {words, left_out, text}
  const [files, setFiles] = useState([]);
  const [busy, setBusy] = useState(""); // "make" | "add" | ""
  const [error, setError] = useState("");
  const [added, setAdded] = useState(null);

  async function make() {
    setBusy("make");
    setError("");
    setAdded(null);
    try {
      setMade({ ...(await makeExtraSheet(styleId, text)), text });
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy("");
    }
  }

  async function add() {
    const problem = checkCount(files, 1, 1, "page");
    if (problem) return setError(problem);
    setBusy("add");
    setError("");
    try {
      setAdded(await addTemplate(styleId, Array.from(files)));
      await refresh();
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy("");
    }
  }

  return (
    <div className="part top-gap">
      <h3>
        Optional: this assignment's own words {added && "✓"}
      </h3>
      <p className="muted small">
        About 5 minutes. The long words this assignment uses again and again go on one page. Write them once, and
        they're pasted in whole like the word sheet words.
      </p>
      {!made || made.text !== text ? (
        <button className="btn" disabled={!styleId || !!busy} onClick={make}>
          {busy === "make" ? "Picking words…" : made ? "Make the page again (text changed)" : "Make my word page"}
        </button>
      ) : (
        <>
          <p className="small">
            {made.words.length} words: <span className="muted">{made.words.join(", ")}</span>
            {made.left_out > 0 && <span className="muted"> ({made.left_out} more didn't fit)</span>}
          </p>
          <p className="muted small">
            <a className="btn small" href={extraSheetUrl(styleId)} download>
              Download page
            </a>{" "}
            print it, write each word in its boxes, photograph it, and add it here (before making another one).
          </p>
          <div className="inline-pick">
            <input type="file" accept="image/jpeg,image/png,application/pdf" onChange={(e) => setFiles(e.target.files)} />
            <button className="btn primary" disabled={!!busy || !files.length} onClick={add}>
              {busy === "add" ? "Reading your page…" : "Add page"}
            </button>
          </div>
        </>
      )}
      {added && <div className="alert ok">Done: your style now has {added.word_count} whole words. Convert again to use them.</div>}
      {added?.warnings?.length > 0 && <div className="alert warn">{added.warnings.join(" ")}</div>}
      {error && <div className="alert error">{error}</div>}
    </div>
  );
}

/** Step 2: upload the assignment file; the backend reads its text. */
function AssignmentStep({ disabled, onLoaded }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function load(file) {
    if (!file) return;
    if (file.size > MAX_MB * 1024 * 1024) return setError(`${file.name} is larger than ${MAX_MB} MB.`);
    setBusy(true);
    setError("");
    try {
      onLoaded(await extractAssignment(file));
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <label>
        Assignment file (PDF, Word .docx or .txt)
        <input type="file" accept={ASSIGNMENT_ACCEPT} disabled={disabled || busy} onChange={(e) => load(e.target.files[0])} />
      </label>
      {disabled && <p className="muted small">Finish step 1 first.</p>}
      {busy && <p className="muted small">Reading the assignment…</p>}
      {error && <div className="alert error">{error}</div>}
    </>
  );
}
