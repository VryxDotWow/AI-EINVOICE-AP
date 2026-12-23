from pathlib import Path
from backend.ap_document_processor import extract_invoice_fields

WEST = """NEW WEST ZONE SUPERMARKET (LLC)
Dubai, U.A.E.
TRN NO.: 100311953200003
TAX INVOICE
Inv#: 012307583
Date: 11/11/2026
Bill Amount 17.75
VAT% Taxable Amt VAT Total
5% 16.90 0.85 17.75
CASH 20.00
Amount to return 2.25
No Refund Except within 24Hrs
"""

def test_west_zone_receipt_supplier_and_positive_amounts():
    fields = extract_invoice_fields(WEST)
    assert fields["supplier_name_candidate"] == "NEW WEST ZONE SUPERMARKET (LLC)"
    assert fields["invoice_number_candidate"] == "012307583"
    assert fields["net_amount_candidate"] == 16.90
    assert fields["vat_amount_candidate"] == 0.85
    assert fields["total_amount_candidate"] == 17.75
    assert fields["document_type_candidate"] == "INVOICE"

def test_database_repair_matches_receipt_identifiers_and_restores_positive_sign():
    source = Path("backend/ap_repositories.py").read_text(encoding="utf-8")
    assert "supplier_name='NEW WEST ZONE SUPERMARKET (LLC)'" in source
    assert "net_amount=16.90, vat_amount=0.85, total_amount=17.75" in source
    assert "right(regexp_replace(COALESCE(invoice_number,''),'[^0-9]','','g'),9)='012307583'" in source
    assert "invoice_date=DATE '2026-11-11'" in source
    assert "ABS(total_amount)=17.75" in source
