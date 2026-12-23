from pathlib import Path

from backend.ap_document_processor import build_extraction_result

ROOT = Path(__file__).resolve().parents[1]


def _parse(name: str, flatten: bool = False):
    text = (ROOT / "samples" / name).read_text(encoding="utf-8")
    if flatten:
        text = " ".join(text.split())
    return build_extraction_result(text, "IMAGE_OCR")


def test_actual_noisy_ocr_extracts_header_and_vat_totals():
    result = _parse("NEW_WEST_ZONE_ACTUAL_OCR_NOISY.txt")
    fields = result["fields"]
    assert fields["supplier_name_candidate"] == "NEW WEST ZONE SUPERMARKET (LLC)"
    assert fields["supplier_trn_candidate"] == "100311953200003"
    assert fields["invoice_number_candidate"] == "012307583"
    assert fields["invoice_date_candidate"] == "11/11/2026"
    assert fields["net_amount_candidate"] == 16.90
    assert fields["vat_amount_candidate"] == 0.85
    assert fields["vat_rate_percent_candidate"] == 5.0
    assert fields["total_amount_candidate"] == 17.75


def test_actual_noisy_ocr_extracts_four_items_without_inventing_words():
    result = _parse("NEW_WEST_ZONE_ACTUAL_OCR_NOISY.txt")
    items = result["items"]
    assert len(items) == 4
    assert [item["description"] for item in items] == [
        "CHIPS CHILLI FL", "DIET SOOM", "HICKEN VIENNA SA", "ESTZONE PLAIN SHOPI"
    ]
    assert round(sum(item["line_total_incl_vat"] for item in items), 2) == 17.75
    assert all("unit price and line VAT" in item["extraction_note"] for item in items)


def test_flattened_database_ocr_is_supported():
    result = _parse("NEW_WEST_ZONE_ACTUAL_OCR_NOISY.txt", flatten=True)
    fields = result["fields"]
    assert fields["invoice_number_candidate"] == "012307583"
    assert fields["supplier_trn_candidate"] == "100311953200003"
    assert fields["net_amount_candidate"] == 16.90
    assert fields["vat_amount_candidate"] == 0.85
    assert fields["total_amount_candidate"] == 17.75
    assert len(result["items"]) == 4


def test_cash_tender_and_change_reconcile_to_invoice_gross():
    fields = _parse("NEW_WEST_ZONE_ACTUAL_OCR_NOISY.txt")["fields"]
    assert fields["payment_method_text_candidate"] == "CASH"
    assert fields["payment_category_candidate"] == "Cash"
    assert fields["cash_tendered_candidate"] == 20.0
    assert fields["change_returned_candidate"] == 2.25
    assert fields["payment_status_candidate"] == "PAID_INDICATED"
    assert fields["payment_review_required"] is False


def test_clean_transcription_regression():
    fields = _parse("NEW_WEST_ZONE_INVOICE_012307583.txt")["fields"]
    assert fields["invoice_number_candidate"] == "012307583"
    assert fields["supplier_trn_candidate"] == "100311953200003"
    assert fields["net_amount_candidate"] == 16.90
    assert fields["vat_amount_candidate"] == 0.85
    assert fields["total_amount_candidate"] == 17.75
