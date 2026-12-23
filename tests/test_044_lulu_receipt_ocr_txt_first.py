from pathlib import Path

from backend.ap_document_processor import build_extraction_result, extract_document_text


def test_lulu_receipt_ocr_txt_first_end_to_end(tmp_path):
    source = Path(__file__).parent / "fixtures" / "lulu_pos_receipt_reference.png"
    ocr_text, method = extract_document_text(source, "image/png")

    # Simulate the worker's mandatory persisted-TXT boundary.
    saved_txt = tmp_path / "lulu_receipt.txt"
    saved_txt.write_text(ocr_text, encoding="utf-8")
    reread_txt = saved_txt.read_text(encoding="utf-8")
    result = build_extraction_result(reread_txt, method)
    fields = result["fields"]

    assert fields["supplier_name_candidate"] == "Lulu Hypermarket"
    assert fields["invoice_number_candidate"] == "241426"
    assert fields["invoice_date_candidate"] == "14-11-2026"
    assert fields["net_amount_candidate"] == 9.29
    assert fields["vat_amount_candidate"] == 0.46
    assert fields["total_amount_candidate"] == 9.75
    assert fields["payment_category_candidate"] == "Cash"
