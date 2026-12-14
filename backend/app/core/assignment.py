"""
Reading the text out of an assignment file (PDF, Word .docx, or plain text).

The Convert page uploads a typed assignment; this module turns it into plain
text that `render.py` can write by hand. No OCR: the file must contain real
text (a PDF exported from Word/Docs, a .docx, a .txt). A photo or scan of a
typed page has no text inside it, so it is rejected with a clear message.

Text from a PDF comes out with a line break at the end of every printed line.
Handwriting re-wraps the text to its own line width, so those breaks are
joined back into paragraphs (see `join_pdf_lines`).
"""
from __future__ import annotations

import io
import re
import zipfile
from pathlib import PurePath
from xml.etree import ElementTree

from app import config
from app.core.charset import WORDS
from app.core.images import is_pdf

# Typographic characters a template doesn't have -> the plain ones it does.
_PLAIN = str.maketrans({
    "\u2018": "'", "\u2019": "'", "\u201a": "'", "\u2032": "'",
    "\u201c": '"', "\u201d": '"', "\u201e": '"', "\u2033": '"',
    "\u2013": "-", "\u2014": "-", "\u2212": "-", "\u2010": "-", "\u2011": "-",
    "\u2022": "-", "\u25cf": "-", "\u25aa": "-", "\u25e6": "-", "\uf0b7": "-",
    "\u2026": "...", "\u00a0": " ", "\u2009": " ", "\u200b": "",
    "\ufb01": "fi", "\ufb02": "fl", "\u00ad": "",
})
_LIST_START = re.compile(r"^\s*(-|\*|\d+[.)]|[a-zA-Z][.)]|Q\d+[.):]?)\s")  # "- ", "1. ", "a) ", "Q3. "
_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


class AssignmentError(ValueError):
    """The file can't be turned into text (wrong type, no text inside, ...)."""


def tidy(text: str) -> str:
    """Plain characters, no trailing spaces, at most one blank line in a row."""
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\t", "    ").translate(_PLAIN)
    lines = [ln.rstrip() for ln in text.split("\n")]
    text = "\n".join(lines)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def join_pdf_lines(lines: list[str]) -> str:
    """Join a PDF's printed lines back into paragraphs.

    A line ends its paragraph when it is followed by a blank line, when it is
    clearly shorter than a full line (the last line of a paragraph), or when
    the next line starts a list item. A word split by a hyphen at the end of a
    line ("exam-" + "ple") is glued back together.
    """
    lines = [ln.strip() for ln in lines]
    full = max((len(ln) for ln in lines), default=0)
    out: list[str] = []
    current = ""
    for i, line in enumerate(lines):
        if not line:
            if current:
                out.append(current)
                current = ""
            out.append("")
            continue
        if current.endswith("-") and line[:1].islower():
            current = current[:-1] + line
        else:
            current = f"{current} {line}" if current else line
        nxt = lines[i + 1] if i + 1 < len(lines) else ""
        if (len(line) < config.PARAGRAPH_SHORT_LINE * full or not nxt
                or _LIST_START.match(nxt)):
            out.append(current)
            current = ""
    if current:
        out.append(current)
    return "\n".join(out)


def _page_lines(page) -> list[str]:
    """Printed lines of one PDF page, with "" where there is a bigger gap.

    A PDF stores no blank lines, only positions. When the step from one line
    to the next is clearly bigger than the usual step, there was an empty
    line (a new paragraph) between them.
    """
    rows = []  # (top y, bottom y, text)
    for block in page.get_text("dict")["blocks"]:
        for line in block.get("lines", []):
            text = "".join(span["text"] for span in line["spans"]).strip()
            if text:
                rows.append((line["bbox"][1], line["bbox"][3], text))
    steps = [b[0] - a[0] for a, b in zip(rows, rows[1:]) if b[0] > a[0]]
    usual = sorted(steps)[len(steps) // 2] if steps else 0
    lines = []
    for i, (top, _, text) in enumerate(rows):
        if i and usual and top - rows[i - 1][0] > config.PARAGRAPH_GAP * usual:
            lines.append("")
        lines.append(text)
    return lines


def _pdf_text(data: bytes) -> str:
    import pymupdf

    with pymupdf.open(stream=data, filetype="pdf") as doc:
        if doc.page_count > config.MAX_PDF_PAGES:
            raise AssignmentError(f"PDF has {doc.page_count} pages; the limit is {config.MAX_PDF_PAGES}.")
        pages = [_page_lines(page) for page in doc]
    text = "\n\n".join(join_pdf_lines(lines) for lines in pages)
    if not text.strip():
        raise AssignmentError("This PDF has no text in it. It is probably a scan or photo. "
                              "Upload the original Word/Docs file or a PDF exported from it, "
                              "or paste the text instead.")
    return text


def _docx_text(data: bytes) -> str:
    """Paragraphs of a Word file, read straight from its XML (word/document.xml)."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            root = ElementTree.fromstring(z.read("word/document.xml"))
    except (zipfile.BadZipFile, KeyError, ElementTree.ParseError):
        raise AssignmentError("This doesn't look like a valid Word (.docx) file.")
    paragraphs = []
    for p in root.iter(f"{_W}p"):
        parts = []
        for node in p.iter():
            if node.tag == f"{_W}t" and node.text:
                parts.append(node.text)
            elif node.tag == f"{_W}tab":
                parts.append("    ")
            elif node.tag in (f"{_W}br", f"{_W}cr"):
                parts.append("\n")
        paragraphs.append("".join(parts))
    return "\n".join(paragraphs)


def _plain_text(data: bytes) -> str:
    for enc in ("utf-8-sig", "cp1252"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def extract_text(filename: str, data: bytes) -> tuple[str, bool]:
    """Text of an assignment file, ready to be handwritten.

    Returns (text, truncated): the text is cut at `MAX_TEXT_CHARS`, and
    `truncated` says whether that happened. Raises AssignmentError with a
    message for the user if the file can't be read.
    """
    ext = PurePath(filename or "").suffix.lower()
    if ext not in config.ASSIGNMENT_EXTENSIONS:
        if ext in {".jpg", ".jpeg", ".png", ".heic", ".webp"}:
            raise AssignmentError("A photo of a typed page has no text inside it (reading it would need OCR). "
                                  "Upload the assignment as PDF, Word (.docx) or .txt, or paste the text.")
        if ext == ".doc":
            raise AssignmentError("Old Word (.doc) files aren't supported. Save it as .docx or PDF first.")
        raise AssignmentError("Upload the assignment as PDF, Word (.docx) or a .txt file.")
    if ext == ".pdf":
        if not is_pdf(data):
            raise AssignmentError("This file is named .pdf but isn't a PDF.")
        raw = _pdf_text(data)
    elif ext == ".docx":
        raw = _docx_text(data)
    else:
        raw = _plain_text(data)
    text = tidy(raw)
    if not text:
        raise AssignmentError("No text found in this file.")
    if len(text) <= config.MAX_TEXT_CHARS:
        return text, False
    cut = text.rfind(" ", 0, config.MAX_TEXT_CHARS)  # don't stop in the middle of a word
    return text[: cut if cut > 0 else config.MAX_TEXT_CHARS], True


def subject_words(text: str) -> list[str]:
    """The assignment's own words worth writing whole on the assignment word page.

    These are the words that make up most of the ink on its pages but are not on
    the common word sheet: "container", "Docker", "virtualisation". A word
    must be at least EXTRA_MIN_LETTERS long and appear EXTRA_MIN_COUNT times;
    the most letters saved (uses x length) come first. Each word is kept in
    the spelling used most often ("Docker", not "docker"). Words are cut out
    the same way `render.py` looks them up: punctuation around them stripped,
    letters only, not in capitals.
    """
    common = {w.lower() for w in WORDS}
    forms: dict[str, dict[str, int]] = {}  # "docker" -> {"Docker": 5, "docker": 1}
    for token in text.split():
        word = token.strip(config.WORD_BANK_STRIP)
        if (len(word) < config.EXTRA_MIN_LETTERS or not word.isalpha() or word.isupper()
                or word.lower() in common):
            continue
        spellings = forms.setdefault(word.lower(), {})
        spellings[word] = spellings.get(word, 0) + 1

    ranked = []
    for key, spellings in forms.items():
        uses = sum(spellings.values())
        if uses >= config.EXTRA_MIN_COUNT:
            # most used spelling; on a tie the lowercase one (it fits mid-sentence)
            best = max(spellings, key=lambda s: (spellings[s], s.islower()))
            ranked.append((uses * len(key), best))
    ranked.sort(key=lambda r: -r[0])  # stable: equal scores keep text order
    return [w for _, w in ranked]
