"""Sequence 283: offline, advisory-only document readiness analyzer.

This module deliberately does NOT perform OCR, alter source files, preprocess
images, change OCR settings, or write to PostgreSQL. It returns metadata and
review advisories for a caller to log or display before the existing OCR stage.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any
import hashlib

SUPPORTED_IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp"}
SUPPORTED_SUFFIXES = SUPPORTED_IMAGE_SUFFIXES | {".pdf"}


@dataclass
class PreOCRReport:
    sequence: str = "283"
    analyzer: str = "VRYX Intelligent Pre-OCR"
    status: str = "ANALYZED"
    file_name: str = ""
    file_size_bytes: int = 0
    sha256: str = ""
    document_type: str = "UNKNOWN"
    mime_guess: str = "application/octet-stream"
    page_count: int | None = None
    pages: list[dict[str, Any]] = field(default_factory=list)
    language_indicators: list[str] = field(default_factory=list)
    readiness: str = "REVIEW"
    advisories: list[str] = field(default_factory=list)
    limitations: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _image_page(path: Path) -> dict[str, Any]:
    from PIL import Image, ImageStat

    with Image.open(path) as image:
        width, height = image.size
        info = image.info or {}
        dpi = info.get("dpi")
        grayscale = image.convert("L")
        stats = ImageStat.Stat(grayscale)
        mean = float(stats.mean[0])
        stddev = float(stats.stddev[0])
        orientation = "LANDSCAPE" if width > height else "PORTRAIT" if height > width else "SQUARE"
        page: dict[str, Any] = {
            "page": 1,
            "width_px": width,
            "height_px": height,
            "orientation": orientation,
            "format": image.format,
            "mode": image.mode,
            "dpi": list(dpi) if isinstance(dpi, tuple) else dpi,
            "grayscale_mean": round(mean, 2),
            "grayscale_stddev": round(stddev, 2),
        }
        if min(width, height) < 700:
            page["advisories"] = ["Low pixel dimensions; inspect legibility before OCR."]
        if stddev < 18:
            page.setdefault("advisories", []).append("Low image contrast; inspect legibility before OCR.")
        if width == height:
            page.setdefault("advisories", []).append("Square page geometry; confirm expected document orientation.")
        return page


def _pdf_pages(path: Path) -> tuple[list[dict[str, Any]], list[str]]:
    try:
        import fitz  # PyMuPDF, optional; metadata inspection only
    except ImportError:
        return [], ["PyMuPDF is unavailable; PDF page geometry could not be inspected."]

    pages: list[dict[str, Any]] = []
    advisories: list[str] = []
    with fitz.open(path) as doc:
        for index, page in enumerate(doc, start=1):
            rect = page.rect
            rotation = int(page.rotation or 0)
            pages.append({
                "page": index,
                "width_pt": round(float(rect.width), 2),
                "height_pt": round(float(rect.height), 2),
                "rotation_degrees": rotation,
                "orientation": "LANDSCAPE" if rect.width > rect.height else "PORTRAIT" if rect.height > rect.width else "SQUARE",
                "has_embedded_text_layer": bool(page.get_text("text").strip()),
            })
            if rotation not in (0, 90, 180, 270):
                advisories.append(f"Page {index}: unusual rotation metadata ({rotation} degrees).")
            if not page.get_text("text").strip():
                advisories.append(f"Page {index}: no embedded text layer detected; image-based OCR may be needed by the existing workflow.")
    return pages, advisories


def analyze_document(file_path: str | Path) -> dict[str, Any]:
    """Return offline document metadata and advisory signals; never edits input."""
    path = Path(file_path)
    report = PreOCRReport(file_name=path.name)
    if not path.exists() or not path.is_file():
        report.status = "ERROR"
        report.readiness = "NOT_READY"
        report.advisories.append("Source file does not exist or is not a regular file.")
        return report.to_dict()

    report.file_size_bytes = path.stat().st_size
    report.sha256 = _sha256(path)
    suffix = path.suffix.lower()
    if suffix not in SUPPORTED_SUFFIXES:
        report.status = "UNSUPPORTED"
        report.readiness = "NOT_READY"
        report.advisories.append(f"Unsupported file extension: {suffix or '(none)'}.")
        return report.to_dict()

    if suffix == ".pdf":
        report.document_type = "PDF_DOCUMENT"
        report.mime_guess = "application/pdf"
        report.pages, pdf_advisories = _pdf_pages(path)
        report.advisories.extend(pdf_advisories)
        report.page_count = len(report.pages) if report.pages else None
        if report.page_count == 0:
            report.status = "ERROR"
            report.readiness = "NOT_READY"
            report.advisories.append("PDF contains no pages or could not be inspected.")
    else:
        report.document_type = "IMAGE_DOCUMENT"
        report.mime_guess = "image/jpeg" if suffix in {".jpg", ".jpeg"} else "image/png" if suffix == ".png" else "image/tiff" if suffix in {".tif", ".tiff"} else "image/bmp"
        try:
            report.pages = [_image_page(path)]
            report.page_count = 1
            report.advisories.extend(report.pages[0].get("advisories", []))
        except Exception as exc:
            report.status = "ERROR"
            report.readiness = "NOT_READY"
            report.advisories.append(f"Image metadata inspection failed: {type(exc).__name__}.")

    report.language_indicators = ["NOT_DETERMINED_PRE_OCR"]
    report.limitations.extend([
        "No OCR or text recognition is performed by this analyzer.",
        "Language cannot be reliably identified before text recognition; the existing OCR workflow remains responsible.",
        "Readiness is advisory only and does not change OCR engine, DPI, resolution, profiles, or preprocessing.",
        "The original source file is opened read-only and is not modified.",
    ])
    if report.status == "ANALYZED":
        report.readiness = "READY_WITH_ADVISORIES" if report.advisories else "READY"
    return report.to_dict()
