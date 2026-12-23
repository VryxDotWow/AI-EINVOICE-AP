from backend.ap_document_processor import extract_invoice_fields


def test_pinoy_corner_receipt_date_is_transaction_date():
    text = """PINOY CORNER RESTAURANT\nTAX INVOICE\nKOT # 374484\nDINE IN\nJOHN 7:43:23 PM 13 Nov 2026 Dine In\nTotal Before VAT 14.29\nVAT Incl. 0.71\nNet. 15.00\n"""
    fields = extract_invoice_fields(text)
    assert fields["invoice_date_candidate"] == "13 Nov 2026"
    assert fields["transaction_date_candidate"] == "13 Nov 2026"
