import { useState } from "react";
import { createStyleFromSamples, extractAssignment, generate, previewPages, saveBlob } from "../api.js";

// Mirror backend/app/config.py
const MIN_NOTE_PHOTOS = 3; // MIN_NOTE_PHOTOS
const MAX_NOTE_FILES = 10; // MAX_SAMPLE_FILES
const MAX_MB = 15; // MAX_UPLOAD_BYTES
const ASSIGNMENT_ACCEPT = ".pdf,.docx,.txt,.md";

/**
 * Convert an assignment into your handwriting, in three steps:
 *  1. Your handwriting: upload at least 3 photos of your notes (or pick a saved style).
 *  2. Your assignment: upload the PDF / Word / text file; check the text it found.
 *  3. Convert: see every page, then export a PDF.
 */
export default function ConvertPage({ styles, refresh, selectedId, onSelect }) {
  const [styleId, setStyleId] = useState(""); // chosen in step 1
  const [assignment, setAssignment] = useState(null); // {filename, text, truncated}
  const [text, setText] = useState("");
  const [paper, setPaper] = useState("ruled");
  const [mistakes, setMistakes] = useState(true);
  const [seed, setSeed] = useState(() => Math.floor(Math.random() * 1e6));
  const [pages, setPages] = useState([]);
  const [convertedKey, setConvertedKey] = useState(""); // what the preview was made from
  const [busy, setBusy] = useState(""); // "convert" | "export" | ""
  const [error, setError] = useState("");

  const options = { paper, mistakes, seed };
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

  async function exportPdf() {
    setBusy("export");
    setError("");
    try {
      const { blob } = await generate({ style_id: styleId, text, options, format: "pdf" });
      const base = (assignment?.filename || "assignment").replace(/\.[^.]+$/, "");
      saveBlob(blob, `${base} - handwritten.pdf`);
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
          <label className="check bottom-gap">
            <input type="checkbox" checked={mistakes} onChange={(e) => setMistakes(e.target.checked)} />
            Add my kind of mistakes (crossed-out words)
          </label>
          <div className="row-actions">
            <button className="btn primary" disabled={!styleId || !text.trim() || !!busy} onClick={convert}>
              {busy === "convert" ? "Writing…" : pages.length ? "Convert again" : "Convert to handwriting"}
            </button>
            <button className="btn" disabled={!pages.length || stale || !!busy} onClick={exportPdf}>
              {busy === "export" ? "Exporting…" : "Export PDF"}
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

/** Step 1: upload photos of your notes, or reuse a style you already have. */
function HandwritingStep({ styles, refresh, styleId, suggestedId, onChosen }) {
  const saved = styles.filter((s) => s.has_habits || s.glyph_count > 0);
  const [mode, setMode] = useState(saved.length ? "saved" : "upload");
  const [pick, setPick] = useState(suggestedId && saved.some((s) => s.style_id === suggestedId) ? suggestedId : saved[0]?.style_id || "");
  const [files, setFiles] = useState([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [learned, setLearned] = useState(null);

  function check(list) {
    const fs = Array.from(list || []);
    const hasPdf = fs.some((f) => f.type === "application/pdf");
    if (fs.length > MAX_NOTE_FILES) return `Choose at most ${MAX_NOTE_FILES} files.`;
    if (fs.length < MIN_NOTE_PHOTOS && !hasPdf)
      return `Choose at least ${MIN_NOTE_PHOTOS} photos of full pages of your notes (or one PDF of several pages).`;
    const big = fs.find((f) => f.size > MAX_MB * 1024 * 1024);
    if (big) return `${big.name} is larger than ${MAX_MB} MB.`;
    return "";
  }

  async function learn() {
    const problem = check(files);
    if (problem) return setError(problem);
    setBusy(true);
    setError("");
    try {
      const r = await createStyleFromSamples("My handwriting", Array.from(files));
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
    <section className="card">
      <h2>1. Your handwriting {styleId && <span className="badge ok">ready</span>}</h2>
      {saved.length > 0 && (
        <div className="segmented">
          <button className={mode === "upload" ? "active" : ""} onClick={() => setMode("upload")}>
            Upload my notes
          </button>
          <button className={mode === "saved" ? "active" : ""} onClick={() => setMode("saved")}>
            Use a saved style
          </button>
        </div>
      )}

      {mode === "saved" ? (
        <div className="inline-pick">
          <select value={pick} onChange={(e) => setPick(e.target.value)}>
            {saved.map((s) => (
              <option key={s.style_id} value={s.style_id}>
                {s.name}
              </option>
            ))}
          </select>
          <button className="btn primary" onClick={() => onChosen(pick)} disabled={!pick}>
            {styleId === pick ? "Selected ✓" : "Use this"}
          </button>
        </div>
      ) : (
        <>
          <p className="muted small">
            Upload at least {MIN_NOTE_PHOTOS} photos of full pages you have written yourself (or a PDF). Take them from
            straight above in good light. The app learns your slant, spacing, size and pen colour from them.
          </p>
          <label>
            Photos of your notes (JPG/PNG/PDF)
            <input type="file" accept="image/jpeg,image/png,application/pdf" multiple onChange={(e) => setFiles(e.target.files)} />
          </label>
          <button className="btn primary" disabled={busy || !files.length} onClick={learn}>
            {busy ? "Learning your handwriting…" : "Learn my handwriting"}
          </button>
          {learned && (
            <div className="alert ok">
              Learned from {learned.words} words on {learned.pages} page(s). Pen colour:{" "}
              <span className="swatch" style={{ background: `rgb(${learned.ink_rgb.join(",")})` }} /> {learned.pen}.
            </div>
          )}
        </>
      )}
      {error && <div className="alert error">{error}</div>}
    </section>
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
