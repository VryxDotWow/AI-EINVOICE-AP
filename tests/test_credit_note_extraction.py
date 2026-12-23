from backend.ap_document_processor import extract_invoice_fields


def test_tax_credit_note_uses_own_number_and_separate_reference():
    text = """Tax Credit Note
Tax Credit Note No. : 6006280000062605251539
Order Date : 25-May-2026
Tax Credit Note Date : 25-May-2026
Ref. Inv. No. : 6006200104142605251535
Reason : Customer Request
"""
    fields = extract_invoice_fields(text)
    assert fields["document_type_candidate"] == "TAX_CREDIT_NOTE"
    assert fields["invoice_number_candidate"] == "6006280000062605251539"
    assert fields["credit_note_number_candidate"] == "6006280000062605251539"
    assert fields["reference_invoice_number_candidate"] == "6006200104142605251535"
    assert fields["invoice_date_candidate"] == "25-May-2026"


def test_credit_note_labels_on_separate_lines():
    text = """Tax Credit Note No.
: 6006280000062605251539
Ref. Inv. No.
: 6006200104142605251535
"""
    fields = extract_invoice_fields(text)
    assert fields["invoice_number_candidate"] == "6006280000062605251539"
    assert fields["reference_invoice_number_candidate"] == "6006200104142605251535"
