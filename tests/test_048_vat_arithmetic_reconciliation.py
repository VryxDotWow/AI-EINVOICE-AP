from backend.ap_document_processor import extract_invoice_fields


def test_wrong_ocr_vat_is_reconciled_to_net_and_gross():
    text = """Lulu Hypermarket (L.L.C.)
TAX INVOICE
Date Time Store POS Receipt
14-11-2026 20:49:57 2262 4 241426
Net Amount 9.29
Total 9.75
VAT Amount 57.00
"""
    fields = extract_invoice_fields(text)
    assert fields["supplier_name_candidate"] == "Lulu Hypermarket"
    assert fields["invoice_number_candidate"] == "241426"
    assert fields["invoice_date_candidate"] == "14-11-2026"
    assert fields["net_amount_candidate"] == 9.29
    assert fields["vat_amount_candidate"] == 0.46
    assert fields["total_amount_candidate"] == 9.75


def test_correct_vat_is_preserved_when_totals_balance():
    text = """Lulu Hypermarket (L.L.C.)
TAX INVOICE
Date Time Store POS Receipt
14-11-2026 20:49:57 2262 4 241426
Net Amount 9.29
VAT Amount 0.46
Total 9.75
"""
    fields = extract_invoice_fields(text)
    assert fields["vat_amount_candidate"] == 0.46
