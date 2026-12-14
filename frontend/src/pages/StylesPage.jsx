import { useEffect, useRef, useState } from "react";
import {
  TEMPLATE_URL,
  WORD_SHEET_URL,
  addSamples,
  addTemplate,
  createStyle,
  createStyleFromSamples,
  debugUrl,
  deleteStyle,
  getStyle,
  glyphUrl,
  wordUrl,
  trainModel,
} from "../api.js";

const MAX_MB = 15;
const ACCEPT = "image/png,image/jpeg,application/pdf";
const POLL_MS = 2000;

// Human-readable names for learned habits (keys come from backend config.DEFAULT_HABITS).
const HABIT_LABELS = {
  slant_deg: ["Slant", (v) => `${v > 0 ? "+" : ""}${v}° ${v > 1 ? "(leans right)" : v < -1 ? "(leans left)" : "(upright)"}`],
  word_gap_ratio: ["Word spacing", (v) => `${v}× x-height`],
  letter_gap_ratio: ["Letter spacing", (v) => `${v}× x-height`],
  size_variation: ["Size changes", (v) => `±${Math.round(v * 100)}%`],
  baseline_wobble: ["Baseline wobble", (v) => `${v}× x-height`],
  line_tilt_deg: ["Line tilt", (v) => `±${v}°`],
  crossout_rate: ["Crossed-out words", (v) => `${(v * 100).toFixed(1)}%`],
  size_on_rule: ["Size on ruled paper", (v) => `${Math.round(v * 100)}% of the line gap`],
  blank_line_rate: ["Empty lines between points", (v) => (v >= 0.2 ? `yes (${Math.round(v * 100)}% of new lines)` : "no")],
};

/** Build a handwriting style: notes (habits) + template (letters) + AI model. */
export default function StylesPage({ styles, refresh, onUseStyle }) {
  return (
    <div className="stack">
      <HowTo />
      <CreateCard refresh={refresh} onUseStyle={onUseStyle} />
      <section className="card">
        <h2>Saved styles</h2>
        {styles.length === 0 && <p className="muted">No styles yet. Create one above.</p>}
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
      <h2>How your style is built</h2>
      <ol className="steps">
        <li>
          <b>Your notes → habits.</b> Upload pages you've already written (PDF or photos). The app measures your
          slant, spacing, size changes, wobble and how often you cross words out.
        </li>
        <li>
          <b>Template → letter shapes.</b>{" "}
          <a className="btn small" href={TEMPLATE_URL} download>
            Download template
          </a>{" "}
          print it at 100%, write each character in its boxes, then add it to the same style.
        </li>
        <li>
          <b>Word sheet → whole words.</b>{" "}
          <a className="btn small" href={WORD_SHEET_URL} download>
            Download word sheet
          </a>{" "}
          write the most common words (the, of, and, is …) once each. They are pasted in whole, exactly as you wrote
          them, so the most frequent words on a page are really yours. Add it like the template.
        </li>
        <li>
          <b>AI model → endless variants.</b> Train a small neural network on your letters so no two letters in a
          long assignment look identical.
        </li>
      </ol>
    </section>
  );
}

function checkFiles(list, max) {
  const files = Array.from(list || []);
  if (files.length === 0) return [null, "Choose at least one file."];
  if (files.length > max) return [null, `Choose at most ${max} files.`];
  const big = files.find((f) => f.size > MAX_MB * 1024 * 1024);
  if (big) return [null, `${big.name} is larger than ${MAX_MB} MB.`];
  return [files, ""];
}

function CreateCard({ refresh, onUseStyle }) {
  const [mode, setMode] = useState("samples"); // "samples" | "template"
  const [name, setName] = useState("");
  const [files, setFiles] = useState([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState(null);
  const max = mode === "samples" ? 10 : 3;

  async function submit(e) {
    e.preventDefault();
    if (!name.trim()) return setError("Give your style a name.");
    const [ok, err] = checkFiles(files, max);
    if (!ok) return setError(err);
    setBusy(true);
    setError("");
    setResult(null);
    try {
      const fn = mode === "samples" ? createStyleFromSamples : createStyle;
      setResult(await fn(name.trim(), ok));
      await refresh();
    } catch (err2) {
      setError(err2.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="card">
      <h2>Create a new style</h2>
      <div className="segmented">
        <button className={mode === "samples" ? "active" : ""} onClick={() => setMode("samples")} type="button">
          From my notes
        </button>
        <button className={mode === "template" ? "active" : ""} onClick={() => setMode("template")} type="button">
          From filled template
        </button>
      </div>
      <form className="upload" onSubmit={submit}>
        <label>
          Style name
          <input value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. My handwriting" maxLength={100} />
        </label>
        <label>
          {mode === "samples" ? "Pages of your writing (PDF/JPG/PNG, up to 10)" : "Template pages (PDF/JPG/PNG, up to 3)"}
          <input type="file" accept={ACCEPT} multiple onChange={(e) => setFiles(e.target.files)} />
        </label>
        <button className="btn primary" disabled={busy}>
          {busy ? "Analysing…" : "Create style"}
        </button>
      </form>
      {error && <div className="alert error">{error}</div>}
      {result && (
        <div className="alert ok">
          <b>Style created.</b>{" "}
          {result.habit_report
            ? `Learned your habits from ${result.habit_report.words} words on ${result.habit_report.pages} page(s).`
            : `${result.glyph_count} letters found.`}
          {result.habit_report && result.glyph_count === 0 && (
            <div className="small">Next: add your filled-in template to this style for your real letter shapes.</div>
          )}
          <Warnings items={result.warnings} />
          <button className="btn" onClick={() => onUseStyle(result.style_id)}>
            Try it →
          </button>
        </div>
      )}
    </section>
  );
}

function Warnings({ items }) {
  if (!items?.length) return null;
  return (
    <ul className="warnings">
      {items.slice(0, 8).map((w, i) => (
        <li key={i}>{w}</li>
      ))}
      {items.length > 8 && <li>…and {items.length - 8} more</li>}
    </ul>
  );
}

/** Hidden file input behind a button. */
function FileButton({ label, max, onFiles, disabled }) {
  const ref = useRef(null);
  return (
    <>
      <button className="btn" disabled={disabled} onClick={() => ref.current?.click()}>
        {label}
      </button>
      <input
        ref={ref}
        type="file"
        accept={ACCEPT}
        multiple={max > 1}
        hidden
        onChange={(e) => {
          onFiles(e.target.files);
          e.target.value = "";
        }}
      />
    </>
  );
}

function Badge({ ok, children }) {
  return <span className={`badge ${ok ? "ok" : ""}`}>{children}</span>;
}

function StyleRow({ style, refresh, onUseStyle }) {
  const [detail, setDetail] = useState(null);
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState("");
  const [msg, setMsg] = useState({ kind: "", text: "" });

  const training = (detail?.model_status ?? style.model_status) === "training";

  async function load() {
    const d = await getStyle(style.style_id);
    setDetail(d);
    return d;
  }

  // While training, poll for progress; refresh the list when it finishes.
  useEffect(() => {
    if (!training) return;
    const t = setInterval(async () => {
      const d = await load();
      if (d.model_status !== "training") {
        clearInterval(t);
        refresh();
      }
    }, POLL_MS);
    return () => clearInterval(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [training]);

  async function toggle() {
    if (!open) await load();
    setOpen(!open);
  }

  async function run(label, fn) {
    setBusy(label);
    setMsg({ kind: "", text: "" });
    try {
      const res = await fn();
      await load();
      await refresh();
      return res;
    } catch (e) {
      setMsg({ kind: "error", text: e.message });
    } finally {
      setBusy("");
    }
  }

  const upload = (label, fn, max) => (list) => {
    const [files, err] = checkFiles(list, max);
    if (!files) return setMsg({ kind: "error", text: err });
    run(label, async () => {
      const r = await fn(style.style_id, files);
      setMsg({ kind: "ok", text: r.habit_report ? `Habits learned from ${r.habit_report.words} words.` : `${r.glyph_count} letters added.` });
      setOpen(true);
    });
  };

  async function remove() {
    if (!window.confirm(`Delete style "${style.name}"? This cannot be undone.`)) return;
    await run("delete", () => deleteStyle(style.style_id));
  }

  const status = detail?.model_status ?? style.model_status;
  const progress = detail?.model_progress;
  const pct = progress?.total ? Math.round((100 * progress.epoch) / progress.total) : 0;
  const firstVariants = detail?.glyphs.filter((g) => g.variant === 0) || [];

  return (
    <div className="style-row">
      <div className="style-head">
        <div>
          <b>{style.name}</b>{" "}
          <Badge ok={style.has_habits}>habits {style.has_habits ? "✓" : "–"}</Badge>{" "}
          <Badge ok={style.glyph_count > 0}>letters {style.glyph_count > 0 ? style.glyph_count : "–"}</Badge>{" "}
          <Badge ok={style.word_count > 0}>words {style.word_count > 0 ? style.word_count : "–"}</Badge>{" "}
          <Badge ok={status === "ready"}>AI {status === "ready" ? "✓" : status === "training" ? "…" : "–"}</Badge>
        </div>
        <div className="row-actions">
          <button className="btn" onClick={toggle}>
            {open ? "Hide" : "Details"}
          </button>
          <FileButton label={busy === "samples" ? "Learning…" : "+ Notes"} max={10} disabled={!!busy}
            onFiles={upload("samples", addSamples, 10)} />
          <FileButton label={busy === "template" ? "Reading…" : "+ Template / word sheet"}
            max={6} disabled={!!busy || training} onFiles={upload("template", addTemplate, 6)} />
          <button className="btn" disabled={!!busy || training || style.glyph_count === 0}
            title={style.glyph_count === 0 ? "Add the template first" : "Train the AI letter model"}
            onClick={() => run("train", () => trainModel(style.style_id))}>
            {training ? `Training ${pct}%` : status === "ready" ? "Retrain AI" : "Train AI"}
          </button>
          <button className="btn primary" onClick={() => onUseStyle(style.style_id)}>
            Use
          </button>
          <button className="btn danger" disabled={training} onClick={remove}>
            Delete
          </button>
        </div>
      </div>

      {training && (
        <div className="progress">
          <div style={{ width: `${pct}%` }} />
          <span className="small muted">
            Epoch {progress?.epoch ?? 0}/{progress?.total ?? "?"}
            {progress?.loss != null && ` · loss ${progress.loss}`} — you can keep using the app.
          </span>
        </div>
      )}
      {msg.text && <div className={`alert ${msg.kind}`}>{msg.text}</div>}
      {status === "failed" && detail?.model_error && <div className="alert error">AI training failed: {detail.model_error}</div>}

      {open && detail && (
        <div className="details">
          {detail.habits && (
            <div>
              <h3>Learned habits</h3>
              <p className="muted small">
                From {detail.habit_report?.words} words, {detail.habit_report?.lines} lines, {detail.habit_report?.pages} page(s).
              </p>
              <table className="habits">
                <tbody>
                  {Object.entries(detail.habits).map(([k, v]) => {
                    const [label, fmt] = HABIT_LABELS[k] || [k, (x) => x];
                    return (
                      <tr key={k}>
                        <td>{label}</td>
                        <td>{fmt(v)}</td>
                      </tr>
                    );
                  })}
                  {detail.habit_report?.ink_rgb && (
                    <tr>
                      <td>Pen colour</td>
                      <td>
                        <span className="swatch" style={{ background: `rgb(${detail.habit_report.ink_rgb.join(",")})` }} />{" "}
                        {detail.habit_report.pen || "custom"}
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
              {detail.debug_images.length > 0 && (
                <>
                  <p className="muted small">
                    What was detected (green = word, red = counted as crossed out, orange = baseline):
                  </p>
                  <div className="debug-grid">
                    {detail.debug_images.map((f) => (
                      <a key={f} href={debugUrl(style.style_id, f)} target="_blank" rel="noreferrer">
                        <img src={debugUrl(style.style_id, f)} alt={f} loading="lazy" />
                      </a>
                    ))}
                  </div>
                </>
              )}
            </div>
          )}
          {detail.model_info && (
            <p className="muted small">
              AI model: trained on {detail.model_info.samples} letters ({detail.model_info.chars} characters),{" "}
              {detail.model_info.epochs} epochs in {detail.model_info.train_seconds}s, final loss {detail.model_info.final_loss}.
            </p>
          )}
          {firstVariants.length > 0 ? (
            <>
              <h3>Letters</h3>
              {detail.missing_chars.length > 0 && (
                <p className="muted small">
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
          ) : (
            <p className="muted small">No letter shapes yet. A stand-in font is used until you add the template.</p>
          )}
          {detail.words.length > 0 && (
            <>
              <h3>Whole words</h3>
              <div className="glyph-grid words">
                {detail.words.filter((w) => w.variant === 0).map((w) => (
                  <figure key={w.file}>
                    <img src={wordUrl(style.style_id, w.file)} alt={w.word} loading="lazy" />
                    <figcaption>{w.word}</figcaption>
                  </figure>
                ))}
              </div>
            </>
          )}
        </div>
      )}
    </div>
  );
}
