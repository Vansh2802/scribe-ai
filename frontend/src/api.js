// Thin wrapper around the FastAPI backend.
// All paths start with /api; Vite's dev server proxies them to port 8000.
// Login uses an httpOnly cookie set by the backend. The browser sends it with
// every same-origin request (fetch and <img>), so no token handling is needed here.

/** Fired on any 401 so App can show the login screen again. */
export const LOGGED_OUT_EVENT = "writelike:logged-out";

/** Turn a failed response into an Error with the backend's message (and .status). */
async function fail(res) {
  if (res.status === 401) window.dispatchEvent(new Event(LOGGED_OUT_EVENT));
  let msg = `${res.status} ${res.statusText}`;
  try {
    const body = await res.json();
    if (typeof body.detail === "string") msg = body.detail;
    else if (Array.isArray(body.detail)) msg = body.detail.map((d) => d.msg).join("; ");
  } catch {
    /* not JSON — keep the status text */
  }
  const err = new Error(msg);
  err.status = res.status;
  throw err;
}

async function json(res) {
  if (!res.ok) await fail(res);
  return res.json();
}

export const TEMPLATE_URL = "/api/template";
export const WORD_SHEET_URL = "/api/template/words";

/** POST a JSON body and parse the JSON reply. */
const postJson = (url, body) =>
  fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }).then(json);

/** The logged-in user ({id, email, created_at}); rejects with status 401 if logged out. */
export const me = () => fetch("/api/auth/me").then(json);

/** Create an account (and log in). Returns {user, access_token}. */
export const register = (email, password) => postJson("/api/auth/register", { email, password });

/** Log in. Returns {user, access_token}. */
export const login = (email, password) => postJson("/api/auth/login", { email, password });

export async function logout() {
  await fetch("/api/auth/logout", { method: "POST" });
}

export const glyphUrl = (styleId, file) => `/api/styles/${styleId}/glyphs/${file}`;
export const wordUrl = (styleId, file) => `/api/styles/${styleId}/words/${file}`;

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

/** New style from filled-in template and/or word sheet scans (letter shapes, whole words). */
export const createStyle = (name, files) => upload("/api/styles", files, name);

/** New style from pages of normal handwriting (learns habits only). */
export const createStyleFromSamples = (name, files) => upload("/api/styles/samples", files, name);

/** Re-learn habits of an existing style from more handwriting pages. */
export const addSamples = (id, files) => upload(`/api/styles/${id}/samples`, files);

/** Add (or replace) the letters and/or whole words of an existing style (only what was uploaded is replaced). */
export const addTemplate = (id, files) => upload(`/api/styles/${id}/template`, files);

/** Pick the assignment's own subject words for one extra page; returns {words, left_out}. */
export const makeExtraSheet = (id, text) => postJson(`/api/styles/${id}/extra-sheet`, { text });

/** Download link of the assignment word page made last for this style. */
export const extraSheetUrl = (id) => `/api/styles/${id}/extra-sheet`;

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

/** Read the text out of an assignment file (PDF / .docx / .txt). Returns {filename, text, chars, truncated}. */
export function extractAssignment(file) {
  const form = new FormData();
  form.append("file", file);
  return fetch("/api/convert/extract", { method: "POST", body: form }).then(json);
}

/** Low-res preview of every page. Returns {pages: [JPEG data URLs]}. */
export const previewPages = (body) => postJson("/api/generate/pages", body);
