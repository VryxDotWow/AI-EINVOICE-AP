from pathlib import Path
from PIL import Image
from backend.intelligent_pre_ocr import analyze_document


def test_analyzes_image_without_modifying_source(tmp_path: Path):
    source = tmp_path / "invoice.png"
    Image.new("RGB", (1200, 1600), "white").save(source)
    before = source.read_bytes()
    result = analyze_document(source)
    assert result["sequence"] == "283"
    assert result["status"] == "ANALYZED"
    assert result["document_type"] == "IMAGE_DOCUMENT"
    assert result["page_count"] == 1
    assert result["pages"][0]["orientation"] == "PORTRAIT"
    assert source.read_bytes() == before


def test_rejects_unsupported_file(tmp_path: Path):
    source = tmp_path / "invoice.docx"
    source.write_text("not an invoice image")
    result = analyze_document(source)
    assert result["status"] == "UNSUPPORTED"
    assert result["readiness"] == "NOT_READY"


def test_missing_file_returns_structured_error(tmp_path: Path):
    result = analyze_document(tmp_path / "missing.pdf")
    assert result["status"] == "ERROR"
    assert result["readiness"] == "NOT_READY"
