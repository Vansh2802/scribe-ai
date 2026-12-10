// Thin wrapper around the FastAPI backend.
// All paths start with /api; Vite's dev server proxies them to port 8000.

/** Turn a failed response into an Error with the backend's message. */
async function fail(res) {
  let msg = `${res.status} ${res.statusText}`;
  try {
    const body = await res.json();
    if (typeof body.detail === "string") msg = body.detail;
    else if (Array.isArray(body.detail)) msg = body.detail.map((d) => d.msg).join("; ");
  } catch {
    /* not JSON — keep the status text */
  }
  throw new Error(msg);
}

async function json(res) {
  if (!res.ok) await fail(res);
  return res.json();
}

export const TEMPLATE_URL = "/api/template";

export const glyphUrl = (styleId, file) => `/api/styles/${styleId}/glyphs/${file}`;

export const listStyles = () => fetch("/api/styles").then(json);

export const getStyle = (id) => fetch(`/api/styles/${id}`).then(json);

export async function deleteStyle(id) {
  const res = await fetch(`/api/styles/${id}`, { method: "DELETE" });
  if (!res.ok) await fail(res);
}

export const debugUrl = (styleId, file) => `/api/styles/${styleId}/debug/${file}`;

/** POST a multipart form with files (+ optional name). */
function upload(url, files, name) {
  const form = new FormData();
  if (name !== undefined) form.append("name", name);
  for (const f of files) form.append("files", f);
  return fetch(url, { method: "POST", body: form }).then(json);
}

/** New style from 1–3 filled-in template scans (letter shapes). */
export const createStyle = (name, files) => upload("/api/styles", files, name);

/** New style from pages of normal handwriting (learns habits only). */
export const createStyleFromSamples = (name, files) => upload("/api/styles/samples", files, name);

/** Re-learn habits of an existing style from more handwriting pages. */
export const addSamples = (id, files) => upload(`/api/styles/${id}/samples`, files);

/** Add (or replace) the letter shapes of an existing style from template scans. */
export const addTemplate = (id, files) => upload(`/api/styles/${id}/template`, files);

/** Start training the AI letter model; poll getStyle() for progress. */
export async function trainModel(id) {
  const res = await fetch(`/api/styles/${id}/train`, { method: "POST" });
  return json(res);
}

/** Low-res first-page preview. Returns a Blob (PNG). `signal` lets us cancel stale requests. */
export async function preview(body, signal) {
  const res = await fetch("/api/generate/preview", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    signal,
  });
  if (!res.ok) await fail(res);
  return res.blob();
}

/** Full-resolution output. Returns {blob, filename}. */
export async function generate(body) {
  const res = await fetch("/api/generate", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!res.ok) await fail(res);
  const cd = res.headers.get("Content-Disposition") || "";
  const filename = /filename="([^"]+)"/.exec(cd)?.[1] || "handwriting";
  return { blob: await res.blob(), filename };
}

/** Make the browser save a Blob as a file. */
export function saveBlob(blob, filename) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
