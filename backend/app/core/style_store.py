"""
Style profiles: in-memory data classes + saving/loading on disk.

Disk layout:
    storage/styles/<style_id>/meta.json
    storage/styles/<style_id>/glyphs/<safe_name>_<variant>.png
"""
from __future__ import annotations

import json
import shutil
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from PIL import Image

from app import config
from app.core.charset import safe_name


@dataclass
class Glyph:
    """One handwritten character image.

    baseline_offset: pixels from the TOP of the image down to the baseline.
    A descender (g, p, y) extends below it, i.e. height > baseline_offset.
    """
    char: str
    variant: int
    image: Image.Image          # RGBA, transparent background
    baseline_offset: int

    @property
    def filename(self) -> str:
        return f"{safe_name(self.char)}_{self.variant}.png"


@dataclass
class StyleProfile:
    """A complete handwriting style: glyphs + summary statistics."""
    name: str
    glyphs: list[Glyph]
    missing_chars: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    style_id: str = ""
    created_at: str = ""
    # Learned from free handwriting pages (see core/learn.py); None = not learned yet.
    habits: dict | None = None
    habit_report: dict | None = None
    # Whole words from the word sheet (char = the word), all scaled to
    # config.WORD_BANK_X_HEIGHT. Empty = no word sheet uploaded.
    words: list[Glyph] = field(default_factory=list)

    def word_bank(self) -> dict[str, list[Glyph]]:
        """Lowercase word -> every written copy of it ("The" and "the" share a key)."""
        out: dict[str, list[Glyph]] = {}
        for w in self.words:
            out.setdefault(w.char.lower(), []).append(w)
        return out

    def by_char(self) -> dict[str, list[Glyph]]:
        """Group glyphs by character -> list of variants."""
        out: dict[str, list[Glyph]] = {}
        for g in self.glyphs:
            out.setdefault(g.char, []).append(g)
        return out

    @property
    def avg_x_height(self) -> float:
        """Average height above the baseline of x-height letters (a, c, e ...).

        Falls back to all lowercase letters, then all glyphs.
        """
        for pool in (config.X_HEIGHT_CHARS, "abcdefghijklmnopqrstuvwxyz", None):
            hs = [g.baseline_offset for g in self.glyphs if pool is None or g.char in pool]
            hs = [h for h in hs if h > 0]
            if hs:
                return sum(hs) / len(hs)
        return 1.0

    @property
    def avg_glyph_height(self) -> float:
        hs = [g.image.height for g in self.glyphs]
        return sum(hs) / len(hs) if hs else 0.0


def new_style_id() -> str:
    """Short random id, e.g. '3f9a1c2b'."""
    return uuid.uuid4().hex[:8]


def style_dir(style_id: str) -> Path:
    """Folder of a style. Rejects ids that could escape the styles folder."""
    if not style_id.isalnum():
        raise ValueError(f"Invalid style id: {style_id!r}")
    return config.STYLES_DIR / style_id


def save_style(profile: StyleProfile) -> StyleProfile:
    """Write glyph PNGs + meta.json. Assigns style_id/created_at if missing.

    Saving over an existing style replaces its glyphs but keeps fields this
    function doesn't manage (e.g. the AI model status).
    """
    profile.style_id = profile.style_id or new_style_id()
    profile.created_at = profile.created_at or datetime.now(timezone.utc).isoformat()
    folder = style_dir(profile.style_id)
    old_meta = load_meta(profile.style_id) if (folder / "meta.json").exists() else {}
    if (folder / "glyphs").exists():
        shutil.rmtree(folder / "glyphs")  # old glyphs are replaced, not mixed
    (folder / "glyphs").mkdir(parents=True, exist_ok=True)

    if (folder / "words").exists():
        shutil.rmtree(folder / "words")
    word_meta = []
    if profile.words:
        (folder / "words").mkdir()
        for i, w in enumerate(profile.words):
            file = f"word_{i:03d}.png"  # numbered: "The" and "the" would clash on Windows
            w.image.save(folder / "words" / file)
            word_meta.append({"word": w.char, "variant": w.variant, "file": file,
                              "baseline_offset": w.baseline_offset})

    glyph_meta = []
    for g in profile.glyphs:
        g.image.save(folder / "glyphs" / g.filename)
        glyph_meta.append({
            "char": g.char, "variant": g.variant, "file": g.filename,
            "width": g.image.width, "height": g.image.height,
            "baseline_offset": g.baseline_offset,
        })
    meta = {
        **old_meta,
        "style_id": profile.style_id,
        "name": profile.name,
        "created_at": profile.created_at,
        "glyph_count": len(profile.glyphs),
        "avg_x_height": round(profile.avg_x_height, 2),
        "avg_glyph_height": round(profile.avg_glyph_height, 2),
        "missing_chars": profile.missing_chars,
        "warnings": profile.warnings,
        "glyphs": glyph_meta,
        "word_count": len(profile.words),
        "words": word_meta,
        "habits": profile.habits,
        "habit_report": profile.habit_report,
        "model_status": old_meta.get("model_status", "none"),
    }
    (folder / "meta.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
    return profile


def load_meta(style_id: str) -> dict:
    """Read meta.json of a style. Raises FileNotFoundError if unknown."""
    path = style_dir(style_id) / "meta.json"
    if not path.exists():
        raise FileNotFoundError(f"Style {style_id} not found")
    return json.loads(path.read_text(encoding="utf-8"))


def load_style(style_id: str) -> StyleProfile:
    """Load a full style profile (with glyph images) from disk."""
    meta = load_meta(style_id)
    folder = style_dir(style_id) / "glyphs"
    glyphs = []
    for gm in meta["glyphs"]:
        with Image.open(folder / gm["file"]) as im:
            glyphs.append(Glyph(gm["char"], gm["variant"], im.convert("RGBA"), gm["baseline_offset"]))
    words = []
    for wm in meta.get("words", []):
        with Image.open(style_dir(style_id) / "words" / wm["file"]) as im:
            words.append(Glyph(wm["word"], wm["variant"], im.convert("RGBA"), wm["baseline_offset"]))
    return StyleProfile(name=meta["name"], glyphs=glyphs, missing_chars=meta["missing_chars"],
                        warnings=meta.get("warnings", []), style_id=meta["style_id"],
                        created_at=meta["created_at"], habits=meta.get("habits"),
                        habit_report=meta.get("habit_report"), words=words)


def update_meta(style_id: str, **fields) -> dict:
    """Change some fields of meta.json (e.g. model_status) and save it."""
    meta = load_meta(style_id)
    meta.update(fields)
    (style_dir(style_id) / "meta.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False),
                                                   encoding="utf-8")
    return meta


def model_path(style_id: str) -> Path:
    """Where the trained AI glyph model of a style is stored."""
    return style_dir(style_id) / "glyph_model.pt"


def list_styles(only: set[str] | None = None) -> list[dict]:
    """Summary of saved styles, newest first. `only` limits it to these ids."""
    out = []
    if config.STYLES_DIR.exists():
        for d in config.STYLES_DIR.iterdir():
            if (only is None or d.name in only) and (d / "meta.json").exists():
                m = load_meta(d.name)
                out.append({"style_id": m["style_id"], "name": m["name"],
                            "created_at": m["created_at"], "glyph_count": m["glyph_count"],
                            "word_count": m.get("word_count", 0),
                            "has_habits": bool(m.get("habits")),
                            "model_status": m.get("model_status", "none")})
    return sorted(out, key=lambda s: s["created_at"], reverse=True)


def delete_style(style_id: str) -> None:
    """Delete a style folder. Raises FileNotFoundError if unknown."""
    folder = style_dir(style_id)
    if not folder.exists():
        raise FileNotFoundError(f"Style {style_id} not found")
    shutil.rmtree(folder)
