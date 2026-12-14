import { useEffect, useRef, useState } from "react";
import { generate, preview, saveBlob } from "../api.js";

// Defaults mirror backend/app/config.py so the UI starts where the API does.
const DEFAULT_OPTIONS = {
  paper: "ruled",
  font_size: null, // null = as big as you write on ruled paper (learned from your notes)
  line_spacing: 9,
  margin_left: 30,
  margin_right: 15,
  margin_top: 25,
  variation: 0.6,
  ink_color: null, // null = keep the pen colour from the scan
  seed: 1,
  use_habits: true, // spacing/slant/wobble learned from your notes
  mistakes: true, // occasional crossed-out typo, at your own rate
  ai_letters: true, // mix in new letter variants from the trained model
  joined: false, // link lowercase letters with pen strokes (cursive prototype)
  real_words: true, // paste whole words from your word sheet where possible
};
const MAX_CHARS = 20000; // a full assignment
const PREVIEW_DELAY_MS = 500; // wait for the user to stop typing

const SAMPLE =
  "The quick brown fox jumps over the lazy dog. 1234567890\n\n" +
  "Dear diary, today I taught a computer to write like me!";

/** Text box + options + live preview + download. */
export default function WritePage({ styles, selectedId, onSelect, goToStyles }) {
  const [text, setText] = useState(SAMPLE);
  const [opts, setOpts] = useState(DEFAULT_OPTIONS);
  const [previewUrl, setPreviewUrl] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [downloading, setDownloading] = useState("");
  const abortRef = useRef(null);

  const set = (key, value) => setOpts((o) => ({ ...o, [key]: value }));

  // Live preview: debounce, cancel the previous request, show the new image.
  useEffect(() => {
    if (!selectedId || !text.trim()) {
      setPreviewUrl("");
      return;
    }
    const timer = setTimeout(async () => {
      abortRef.current?.abort();
      const ctrl = new AbortController();
      abortRef.current = ctrl;
      setLoading(true);
      try {
        const blob = await preview({ style_id: selectedId, text, options: opts }, ctrl.signal);
        setPreviewUrl((old) => {
          if (old) URL.revokeObjectURL(old);
          return URL.createObjectURL(blob);
        });
        setError("");
      } catch (e) {
        if (e.name !== "AbortError") setError(e.message);
      } finally {
        if (abortRef.current === ctrl) setLoading(false);
      }
    }, PREVIEW_DELAY_MS);
    return () => clearTimeout(timer);
  }, [selectedId, text, opts]);

  async function download(format) {
    setDownloading(format);
    setError("");
    try {
      const { blob, filename } = await generate({ style_id: selectedId, text, options: opts, format });
      saveBlob(blob, filename);
    } catch (e) {
      setError(e.message);
    } finally {
      setDownloading("");
    }
  }

  if (styles.length === 0) {
    return (
      <section className="card empty">
        <h2>No handwriting style yet</h2>
        <p>Upload a filled-in template first.</p>
        <button className="btn primary" onClick={goToStyles}>
          Create my style →
        </button>
      </section>
    );
  }

  return (
    <div className="write-layout">
      <div className="stack">
        <section className="card">
          <label>
            Handwriting style
            <select value={selectedId} onChange={(e) => onSelect(e.target.value)}>
              {styles.map((s) => (
                <option key={s.style_id} value={s.style_id}>
                  {s.name} ({s.glyph_count} glyphs)
                </option>
              ))}
            </select>
          </label>
          <StyleStatus style={styles.find((s) => s.style_id === selectedId)} />
          <label>
            Text
            <textarea
              value={text}
              maxLength={MAX_CHARS}
              rows={9}
              onChange={(e) => setText(e.target.value)}
              placeholder="Type or paste your text…"
            />
          </label>
          <div className="muted right">
            {text.length} / {MAX_CHARS}
          </div>
        </section>

        <OptionsPanel opts={opts} set={set} reset={() => setOpts(DEFAULT_OPTIONS)} />

        <section className="card">
          <div className="row-actions">
            <button className="btn primary" disabled={!!downloading || !text.trim()} onClick={() => download("pdf")}>
              {downloading === "pdf" ? "Rendering…" : "Download PDF"}
            </button>
            <button className="btn" disabled={!!downloading || !text.trim()} onClick={() => download("png")}>
              {downloading === "png" ? "Rendering…" : "Download PNG"}
            </button>
          </div>
          <p className="muted small">Multi-page PNG downloads come as a ZIP. Long assignments take a few seconds per page.</p>
        </section>
      </div>

      <section className="card preview-card">
        <div className="preview-head">
          <h2>Preview</h2>
          <span className="muted small">{loading ? "Updating…" : "First page, low resolution"}</span>
        </div>
        {error && <div className="alert error">{error}</div>}
        <div className={`preview ${loading ? "dim" : ""}`}>
          {previewUrl ? <img src={previewUrl} alt="Handwritten preview" /> : <p className="muted">Type something…</p>}
        </div>
      </section>
    </div>
  );
}

/** One line saying which parts of "you" this style has. */
function StyleStatus({ style }) {
  if (!style) return null;
  const parts = [
    style.glyph_count > 0 ? "your letters" : "stand-in font (add template)",
    style.has_habits ? "your habits" : "default spacing (add notes)",
    style.model_status === "ready" ? "AI variants" : null,
  ].filter(Boolean);
  return <p className="muted small status-line">Using: {parts.join(" · ")}</p>;
}

function Slider({ label, value, min, max, step, onChange, format = (v) => v }) {
  return (
    <label className="slider">
      <span>
        {label} <b>{format(value)}</b>
      </span>
      <input type="range" min={min} max={max} step={step} value={value} onChange={(e) => onChange(Number(e.target.value))} />
    </label>
  );
}

function Toggle({ label, checked, onChange }) {
  return (
    <label className="check">
      <input type="checkbox" checked={checked} onChange={(e) => onChange(e.target.checked)} />
      {label}
    </label>
  );
}

function OptionsPanel({ opts, set, reset }) {
  const keepInk = opts.ink_color === null;
  return (
    <section className="card">
      <div className="preview-head">
        <h2>Options</h2>
        <button className="btn small" onClick={reset}>
          Reset
        </button>
      </div>

      <div className="segmented">
        {["ruled", "plain", "grid"].map((p) => (
          <button key={p} className={opts.paper === p ? "active" : ""} onClick={() => set("paper", p)}>
            {p}
          </button>
        ))}
      </div>

      <Slider label="Messiness" value={opts.variation} min={0} max={1} step={0.05} onChange={(v) => set("variation", v)} format={(v) => `${Math.round(v * 100)}%`} />
      <Slider label="Text size" value={opts.font_size ?? 0.38} min={0.2} max={0.6} step={0.01} onChange={(v) => set("font_size", v)} format={(v) => (opts.font_size === null ? "yours" : v.toFixed(2))} />
      <Slider label="Line spacing" value={opts.line_spacing} min={6} max={14} step={0.5} onChange={(v) => set("line_spacing", v)} format={(v) => `${v} mm`} />
      <Slider label="Left margin" value={opts.margin_left} min={10} max={50} step={1} onChange={(v) => set("margin_left", v)} format={(v) => `${v} mm`} />

      <div className="ink">
        <label className="check">
          <input type="checkbox" checked={keepInk} onChange={(e) => set("ink_color", e.target.checked ? null : "#1a237e")} />
          Keep my pen colour
        </label>
        {!keepInk && <input type="color" value={opts.ink_color} onChange={(e) => set("ink_color", e.target.value)} />}
      </div>

      <div className="toggles">
        <Toggle label="Use my habits (spacing, slant, wobble)" checked={opts.use_habits} onChange={(v) => set("use_habits", v)} />
        <Toggle label="Add my kind of mistakes (crossed-out words)" checked={opts.mistakes} onChange={(v) => set("mistakes", v)} />
        <Toggle label="AI letter variants" checked={opts.ai_letters} onChange={(v) => set("ai_letters", v)} />
        <Toggle label="Whole words from my word sheet" checked={opts.real_words} onChange={(v) => set("real_words", v)} />
        <Toggle label="Join letters (cursive, experimental)" checked={opts.joined} onChange={(v) => set("joined", v)} />
      </div>

      <div className="seed">
        <span className="muted small">Variation seed {opts.seed}</span>
        <button className="btn small" onClick={() => set("seed", Math.floor(Math.random() * 1e6))}>
          Shuffle
        </button>
      </div>
    </section>
  );
}
