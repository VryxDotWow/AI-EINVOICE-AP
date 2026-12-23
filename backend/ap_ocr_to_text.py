from __future__ import annotations

import re
from pathlib import Path


def _clean_text(value: str) -> str:
    return re.sub(r"[ \t]+", " ", value.replace("\x00", " ")).strip()


def extract_document_text(path: str | Path, mime_type: str = "") -> tuple[str, str]:
    """Extract searchable PDF text or OCR an image when Tesseract is installed."""
    file_path = Path(path)
    suffix = file_path.suffix.lower()
    if suffix == ".pdf" or mime_type == "application/pdf":
        import fitz
        pages: list[str] = []
        used_ocr = False
        with fitz.open(file_path) as document:
            for page in document:
                page_text = page.get_text("text", sort=False)
                if not page_text.strip():
                    import pytesseract
                    from PIL import Image
                    import io
                    pix = page.get_pixmap(matrix=fitz.Matrix(2, 2), alpha=False)
                    image = Image.open(io.BytesIO(pix.tobytes("png"))).convert("RGB")
                    page_text = pytesseract.image_to_string(image, config="--psm 6")
                    used_ocr = True
                pages.append(page_text)
        combined = _clean_text("\n".join(pages))
        return combined, "PDF_TEXT_AND_OCR" if used_ocr else "PDF_TEXT"
    if suffix in {".jpg", ".jpeg", ".png"}:
        from PIL import Image
        import pytesseract
        with Image.open(file_path) as image_file:
            text = pytesseract.image_to_string(image_file.convert("RGB"), config="--psm 6")
        return _clean_text(text), "IMAGE_OCR"
    raise ValueError("Unsupported document type for extraction.")

