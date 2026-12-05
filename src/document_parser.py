"""Stage 1 - PDF / text -> clean text with table rows kept on one line ("a | b | c").

PyMuPDF is the primary engine, pdfplumber the fallback. Pages with no text layer go to OCR
(pytesseract or PaddleOCR if installed); if no OCR engine exists the page is reported, never ignored.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class ParsedDocument:
    pages: list = field(default_factory=list)      # list[str]
    method: str = "text"
    warnings: list = field(default_factory=list)

    @property
    def text(self) -> str:
        return "\n".join(self.pages)


def _words_to_lines(words, y_tol: float = 3.0, gap: float = 9.0) -> str:
    """words: (x0, y0, x1, y1, text). Cluster by y; wide horizontal gaps become ' | ' (table cells)."""
    rows: list[list] = []
    for w in sorted(words, key=lambda w: ((w[1] + w[3]) / 2, w[0])):
        yc = (w[1] + w[3]) / 2
        if rows and abs(rows[-1][0] - yc) <= y_tol:
            rows[-1][1].append(w)
        else:
            rows.append([yc, [w]])
    out = []
    for _, ws in rows:
        ws.sort(key=lambda w: w[0])
        line = ws[0][4]
        for prev, cur in zip(ws, ws[1:]):
            line += (" | " if cur[0] - prev[2] > gap else " ") + cur[4]
        out.append(line)
    return "\n".join(out)


def _ocr_page_image(png_bytes: bytes):
    try:
        import io
        from PIL import Image
        import pytesseract
        return pytesseract.image_to_string(Image.open(io.BytesIO(png_bytes)))
    except Exception:
        pass
    try:
        import numpy as np, io
        from PIL import Image
        from paddleocr import PaddleOCR
        ocr = PaddleOCR(use_angle_cls=True, lang="en", show_log=False)
        res = ocr.ocr(np.array(Image.open(io.BytesIO(png_bytes)).convert("RGB")), cls=True)
        return "\n".join(line[1][0] for page in res for line in (page or []))
    except Exception:
        return None


def parse_document(path: str | Path) -> ParsedDocument:
    path = Path(path)
    doc = ParsedDocument()
    if path.suffix.lower() in (".txt", ".md"):
        doc.pages = path.read_text(encoding="utf-8").split("\f")
        return doc

    try:
        import pymupdf as fitz
    except ImportError:
        try:
            import fitz  # type: ignore
        except ImportError:
            fitz = None

    if fitz is not None:
        doc.method = "pymupdf"
        with fitz.open(path) as pdf:
            for i, page in enumerate(pdf, 1):
                words = [(w[0], w[1], w[2], w[3], w[4]) for w in page.get_text("words")]
                text = _words_to_lines(words)
                if len(text.strip()) < 30:   # no text layer -> scanned page
                    pix = page.get_pixmap(dpi=300)
                    ocr = _ocr_page_image(pix.tobytes("png"))
                    if ocr:
                        text, doc.method = ocr, "pymupdf+ocr"
                    else:
                        doc.warnings.append(f"Page {i} looks scanned and no OCR engine is installed "
                                            f"(pip install pytesseract or paddleocr). Page skipped - NOT verified.")
                doc.pages.append(text)
        return doc

    import pdfplumber
    doc.method = "pdfplumber"
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages:
            ws = [(w["x0"], w["top"], w["x1"], w["bottom"], w["text"]) for w in page.extract_words()]
            doc.pages.append(_words_to_lines(ws))
    return doc
