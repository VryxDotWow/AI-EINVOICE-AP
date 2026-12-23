from backend.ap_document_processor import extract_invoice_fields


def test_numeric_reference_is_not_selected_as_supplier_name():
    text = """602262004 04948
Invoice No.
12345678
NEW WEST ZONE SUPERMARKET LLC
Invoice Date
11 Nov 2026
AED
Subtotal AED 16.90
VAT AED 0.85
TOTAL AED 17.75
"""
    fields = extract_invoice_fields(text)
    assert fields["supplier_name_candidate"] == "NEW WEST ZONE SUPERMARKET LLC"


def test_split_invoice_number_label_recovers_number_from_following_lines():
    text = """NEW WEST ZONE SUPERMARKET LLC
Invoice No
12345678
Invoice Date
11 Nov 2026
"""
    fields = extract_invoice_fields(text)
    assert fields["invoice_number_candidate"] == "12345678"


def test_numeric_only_document_header_does_not_become_supplier():
    text = """602262004 04948
Invoice number pending
"""
    fields = extract_invoice_fields(text)
    assert fields["supplier_name_candidate"] is None
