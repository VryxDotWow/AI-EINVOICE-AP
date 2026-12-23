from backend.ap_document_processor import extract_invoice_fields


def test_invoice_date_numeric_slash():
    assert extract_invoice_fields("Invoice Date: 01/07/2026")["invoice_date_candidate"] == "01/07/2026"


def test_invoice_date_next_line():
    text = "Invoice Date\n01-07-2026\nInvoice No\n1007"
    fields = extract_invoice_fields(text)
    assert fields["invoice_date_candidate"] == "01-07-2026"
    assert fields["invoice_number_candidate"] == "1007"


def test_invoice_date_iso():
    assert extract_invoice_fields("Transaction Date: 2026-07-01")["invoice_date_candidate"] == "2026-07-01"


def test_invoice_date_month_name():
    assert extract_invoice_fields("Invoice Date: 1 Jul 2026")["invoice_date_candidate"] == "1 Jul 2026"


def test_pos_numeric_date_with_time():
    text = "Date Time Store POS Receipt\n14-11-2026 20:49:57 2262 4 241426"
    assert extract_invoice_fields(text)["invoice_date_candidate"] == "14-11-2026"


def test_lulu_png_pipeline_emits_date_candidate():
    from pathlib import Path
    from backend.ap_document_processor import extract_document_text, build_extraction_result

    image_path = Path(__file__).parent / "fixtures" / "lulu_pos_receipt_reference.png"
    text, method = extract_document_text(image_path, "image/png")
    assert method == "IMAGE_OCR_MULTI_PASS"
    assert text.strip()
    fields = build_extraction_result(text, method)["fields"]
    assert fields["invoice_date_candidate"] == "14-11-2026"
