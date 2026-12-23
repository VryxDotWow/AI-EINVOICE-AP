from pathlib import Path

from backend.ap_document_processor import extract_invoice_fields, extract_invoice_items


def test_pos_receipt_reference_row_is_not_misread_as_amount_or_item(tmp_path):
    # OCR text as it was recognized from the user's receipt screenshot.
    ocr_output = """Screenshot 2026-11-16 032812.png
Date 1 ime store POS Receipt
14-11-2026 20:49:57 2262 4 241426
"""
    txt_path = tmp_path / "receipt_ocr.txt"
    txt_path.write_text(ocr_output, encoding="utf-8")

    # Stage 2 must parse the saved TXT content, not the original image.
    saved_text = txt_path.read_text(encoding="utf-8")
    fields = extract_invoice_fields(saved_text)

    assert fields["invoice_number_candidate"] == "241426"
    assert fields["invoice_date_candidate"] == "14-11-2026"
    assert fields["total_amount_candidate"] is None
    assert fields["vat_amount_candidate"] is None
    assert fields["net_amount_candidate"] is None
    assert extract_invoice_items(saved_text) == []


def test_receipt_tax_summary_extracts_gross_not_receipt_reference():
    text = """LULU HYPERMARKET LLC
Total 9.75
CASH AED 10.00
CASH Change 0.25
Tax% VAT% BeforeVAT Incl.VAT VAT
S2 5 9.29 9.75 0.46
Date Time Store POS Receipt
14-11-2026 20:49:57 2262 4 241426
"""
    fields = extract_invoice_fields(text)
    assert fields["invoice_number_candidate"] == "241426"
    assert fields["invoice_date_candidate"] == "14-11-2026"
    assert fields["net_amount_candidate"] == 9.29
    assert fields["vat_amount_candidate"] == 0.46
    assert fields["total_amount_candidate"] == 9.75
