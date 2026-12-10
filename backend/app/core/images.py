"""
Loading uploads: photos (JPG/PNG) and PDFs -> list of OpenCV images.

Every upload in the app goes through `load_pages`, so any feature that accepts
an image also accepts a multi-page PDF (each page becomes one image).
"""
from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

from app import config


def is_pdf(data: bytes) -> bool:
    """PDF files always start with the bytes '%PDF'."""
    return data[:4] == b"%PDF"


def _pdf_to_images(data: bytes, dpi: int) -> list[np.ndarray]:
    """Render every PDF page to a BGR image using PyMuPDF."""
    import pymupdf  # imported here so the rest of the app works without it

    pages = []
    with pymupdf.open(stream=data, filetype="pdf") as doc:
        if doc.page_count > config.MAX_PDF_PAGES:
            raise ValueError(f"PDF has {doc.page_count} pages; the limit is {config.MAX_PDF_PAGES}.")
        for page in doc:
            pix = page.get_pixmap(dpi=dpi)
            arr = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width, pix.n)
            code = cv2.COLOR_RGBA2BGR if pix.n == 4 else cv2.COLOR_RGB2BGR
            pages.append(cv2.cvtColor(arr, code))
    return pages


def load_pages(src: Path | bytes, dpi: int = config.PDF_RENDER_DPI) -> list[np.ndarray]:
    """Load a photo or PDF (path or raw bytes) as a list of BGR images.

    Raises ValueError with a friendly message if the data can't be decoded.
    """
    data = bytes(src) if isinstance(src, (bytes, bytearray)) else Path(src).read_bytes()
    if is_pdf(data):
        pages = _pdf_to_images(data, dpi)
        if not pages:
            raise ValueError("The PDF has no pages.")
        return pages
    img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("Could not decode image. Upload a JPG, PNG or PDF.")
    return [img]
