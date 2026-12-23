from pathlib import Path
from backend.ap_document_processor import extract_invoice_fields


def test_new_west_actual_noisy_txt_extracts_date_and_aed():
    text = (Path(__file__).parents[1] / "samples" / "NEW_WEST_ZONE_ACTUAL_OCR_NOISY.txt").read_text(encoding="utf-8")
    fields = extract_invoice_fields(text)
    assert fields["invoice_date_candidate"] == "11/11/2026"
    assert fields["transaction_date_candidate"] == "11/11/2026"
    assert fields["currency_candidate"] == "AED"
    assert fields["invoice_number_candidate"] == "012307583"


def test_new_west_clean_txt_extracts_date_and_aed():
    text = (Path(__file__).parents[1] / "samples" / "NEW_WEST_ZONE_INVOICE_012307583.txt").read_text(encoding="utf-8")
    fields = extract_invoice_fields(text)
    assert fields["invoice_date_candidate"] == "11/11/2026"
    assert fields["transaction_date_candidate"] == "11/11/2026"
    assert fields["currency_candidate"] == "AED"
