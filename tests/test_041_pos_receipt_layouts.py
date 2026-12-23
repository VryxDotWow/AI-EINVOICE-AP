from backend.ap_document_processor import extract_invoice_fields


def _lulu_receipt_text():
    return """LULU HYPERMARKET LLC
TAX INVOICE
Fairy Dishwash Original 400ml 9.75
Total 9.75
Items : 1
CASH AED 10.00
CASH Change 0.25
Tax inclusive
Tax% VAT% BeforeVAT Incl.VAT VAT
S2 5 9.29 9.75 0.46
Served by: Yougenait Lepcha
Date Time Store POS Receipt
14-11-2026 20:49:57 2262 4 241426
"""


def test_pos_receipt_extracts_receipt_reference_date_and_tax_columns():
    fields = extract_invoice_fields(_lulu_receipt_text())
    assert fields["invoice_number_candidate"] == "241426"
    assert fields["invoice_date_candidate"] == "14-11-2026"
    assert fields["net_amount_candidate"] == 9.29
    assert fields["vat_amount_candidate"] == 0.46
    assert fields["total_amount_candidate"] == 9.75
    assert fields["payment_method_text_candidate"] == "CASH"
    assert fields["cash_tendered_candidate"] == 10.0
    assert fields["change_returned_candidate"] == 0.25
    assert fields["payment_status_candidate"] == "PAID_INDICATED"


def test_pos_receipt_tax_columns_work_when_text_is_flattened():
    fields = extract_invoice_fields(" ".join(_lulu_receipt_text().split()))
    assert fields["net_amount_candidate"] == 9.29
    assert fields["vat_amount_candidate"] == 0.46
    assert fields["total_amount_candidate"] == 9.75
