from backend.ap_document_processor import extract_invoice_fields


def test_west_zone_pos_receipt_extracts_bill_and_vat_summary():
    text = """NWZ WEST ZONE SUPERMARKET
BURJUMAN, DUBAI, (U.A.E)
TRN NO.: 100311953200003
TAX INVOICE
Inv# 022055989
Date :16/12/2026
Items- 5 Bill Amount 21.45
VISA CARD 21.45
VAT% Taxable Amt VAT Total
5% 20.43 1.02 21.45
"""
    fields = extract_invoice_fields(text)
    assert fields["currency_candidate"] == "AED"
    assert fields["net_amount_candidate"] == 20.43
    assert fields["vat_amount_candidate"] == 1.02
    assert fields["vat_rate_percent_candidate"] == 5.0
    assert fields["total_amount_candidate"] == 21.45
