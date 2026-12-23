from backend.ap_document_processor import extract_invoice_fields


def test_west_zone_no_refund_policy_does_not_turn_purchase_negative():
    text = """NEW WEST ZONE SUPERMARKET (LLC)
TAX INVOICE
Inv# 012307583
Date 11/11/2026
Bill Amount 17.75
CASH 20.00
Amount to return 2.25
VAT% Taxable Amt VAT Total
5% 16.90 0.85 17.75
No Refund Except within 24Hrs
"""
    fields = extract_invoice_fields(text)
    assert fields["document_type_candidate"] == "INVOICE"
    assert fields["net_amount_candidate"] == 16.90
    assert fields["vat_amount_candidate"] == 0.85
    assert fields["total_amount_candidate"] == 17.75


def test_lulu_pos_tax_summary_overrides_bad_generic_ocr_amounts():
    text = """Lulu Hypermarket (L.L.C.)
Tax Invoice
Total 9.75
CASH AED 10.00
Change 0.25
Tax% VAT% BeforeVAT Incl.VAT VAT
S2 5 9.29 9.75 0.46
Date 14-11-2026 20:49:57 2262 4 241426
"""
    fields = extract_invoice_fields(text)
    assert fields["document_type_candidate"] == "INVOICE"
    assert fields["net_amount_candidate"] == 9.29
    assert fields["vat_amount_candidate"] == 0.46
    assert fields["total_amount_candidate"] == 9.75


def test_actual_tax_credit_note_remains_negative():
    text = """Majid Al Futtaim Hypermarkets LLC
Tax Credit Note
Tax Credit Note No. 6006280000062605251539
Total Amount Incl. VAT AED -33.00
VAT %
Amount Excl. VAT
VAT Amount
5 %
-31.43
-1.57
"""
    fields = extract_invoice_fields(text)
    assert fields["document_type_candidate"] == "TAX_CREDIT_NOTE"
    assert fields["total_amount_candidate"] == -33.00



def test_real_west_zone_saved_ocr_fixture_is_positive_purchase():
    from pathlib import Path
    text = Path("data/Extracted-Text/51b16363-3c9c-4366-90c8-ab7720e1a119.txt").read_text(encoding="utf-8")
    fields = extract_invoice_fields(text)
    assert fields["document_type_candidate"] == "INVOICE"
    assert (fields["net_amount_candidate"], fields["vat_amount_candidate"], fields["total_amount_candidate"]) == (16.90, 0.85, 17.75)


def test_real_credit_note_saved_ocr_fixture_stays_negative():
    from pathlib import Path
    text = Path("data/Extracted-Text/218e7bda-9793-44e3-8ce7-7398a4ca0962.txt").read_text(encoding="utf-8")
    fields = extract_invoice_fields(text)
    assert fields["document_type_candidate"] == "TAX_CREDIT_NOTE"
    assert (fields["net_amount_candidate"], fields["vat_amount_candidate"], fields["total_amount_candidate"]) == (-31.43, -1.57, -33.0)
