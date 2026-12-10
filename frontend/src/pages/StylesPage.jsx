import { useState } from "react";
import { TEMPLATE_URL, createStyle, deleteStyle, getStyle, glyphUrl } from "../api.js";

const MAX_FILES = 3;
const MAX_MB = 15;

/** Upload scans → new style; list existing styles with a glyph preview. */
export default function StylesPage({ styles, refresh, onUseStyle }) {
  return (
    <div className="stack">
      <HowTo />
      <UploadCard refresh={refresh} onUseStyle={onUseStyle} />
      <section className="card">
        <h2>Saved styles</h2>
        {styles.length === 0 && <p className="muted">No styles yet. Upload your filled sheet above.</p>}
        <div className="style-list">
          {styles.map((s) => (
            <StyleRow key={s.style_id} style={s} refresh={refresh} onUseStyle={onUseStyle} />
          ))}
        </div>
      </section>
    </div>
  );
}

function HowTo() {
  return (
    <section className="card">
      <h2>Create your handwriting style</h2>
      <ol className="steps">
        <li>
          <a className="btn" href={TEMPLATE_URL} download>
            Download template (PDF)
          </a>{" "}
          and print it at <b>100% / actual size</b>.
        </li>
        <li>Write one character per box with a black or blue pen, sitting on the dotted line.</li>
        <li>Photograph or scan each page flat, with all 4 black corner squares visible.</li>
        <li>Upload the pages below (any order).</li>
      </ol>
    </section>
  );
}

function UploadCard({ refresh, onUseStyle }) {
  const [name, setName] = useState("");
  const [files, setFiles] = useState([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState(null);

  function pickFiles(e) {
    const chosen = Array.from(e.target.files || []);
    setError("");
    if (chosen.length > MAX_FILES) return setError(`Choose at most ${MAX_FILES} images.`);
    const big = chosen.find((f) => f.size > MAX_MB * 1024 * 1024);
    if (big) return setError(`${big.name} is larger than ${MAX_MB} MB.`);
    setFiles(chosen);
  }

  async function submit(e) {
    e.preventDefault();
    if (!name.trim()) return setError("Give your style a name.");
    if (files.length === 0) return setError("Choose at least one image.");
    setBusy(true);
    setError("");
    setResult(null);
    try {
      const res = await createStyle(name.trim(), files);
      setResult(res);
      await refresh();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="card">
      <h2>Upload scans</h2>
      <form className="upload" onSubmit={submit}>
        <label>
          Style name
          <input value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. My notes" maxLength={100} />
        </label>
        <label>
          Scanned pages (JPG/PNG, up to {MAX_FILES})
          <input type="file" accept="image/png,image/jpeg" multiple onChange={pickFiles} />
        </label>
        <button className="btn primary" disabled={busy}>
          {busy ? "Processing… (can take ~10 s)" : "Create style"}
        </button>
      </form>
      {error && <div className="alert error">{error}</div>}
      {result && (
        <div className="alert ok">
          <b>Style created</b> — {result.glyph_count} glyphs found.
          {result.missing_chars.length > 0 && (
            <div>
              Missing characters: <code>{result.missing_chars.join(" ")}</code> (a fallback will be used)
            </div>
          )}
          {result.warnings.length > 0 && (
            <ul className="warnings">
              {result.warnings.map((w, i) => (
                <li key={i}>{w}</li>
              ))}
            </ul>
          )}
          <button className="btn" onClick={() => onUseStyle(result.style_id)}>
            Start writing with it →
          </button>
        </div>
      )}
    </section>
  );
}

function StyleRow({ style, refresh, onUseStyle }) {
  const [detail, setDetail] = useState(null);
  const [open, setOpen] = useState(false);

  async function toggle() {
    if (!open && !detail) setDetail(await getStyle(style.style_id));
    setOpen(!open);
  }

  async function remove() {
    if (!window.confirm(`Delete style "${style.name}"? This cannot be undone.`)) return;
    await deleteStyle(style.style_id);
    refresh();
  }

  // show only variant 0 of each char in the preview grid
  const firstVariants = detail?.glyphs.filter((g) => g.variant === 0) || [];

  return (
    <div className="style-row">
      <div className="style-head">
        <div>
          <b>{style.name}</b>
          <span className="muted">
            {" "}
            · {style.glyph_count} glyphs · {new Date(style.created_at).toLocaleString()}
          </span>
        </div>
        <div className="row-actions">
          <button className="btn" onClick={toggle}>
            {open ? "Hide glyphs" : "View glyphs"}
          </button>
          <button className="btn primary" onClick={() => onUseStyle(style.style_id)}>
            Use
          </button>
          <button className="btn danger" onClick={remove}>
            Delete
          </button>
        </div>
      </div>
      {open && detail && (
        <>
          {detail.missing_chars.length > 0 && (
            <p className="muted">
              Missing: <code>{detail.missing_chars.join(" ")}</code>
            </p>
          )}
          <div className="glyph-grid">
            {firstVariants.map((g) => (
              <figure key={g.file}>
                <img src={glyphUrl(style.style_id, g.file)} alt={g.char} loading="lazy" />
                <figcaption>{g.char}</figcaption>
              </figure>
            ))}
          </div>
        </>
      )}
    </div>
  );
}
