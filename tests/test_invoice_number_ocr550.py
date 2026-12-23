from ap_document_processor import extract_invoice_fields, OCR_DPI

def test_order_is_not_invoice_number():
    text = """Tax Invoice\nInvoice No.\nOrder\nPayment Type :01-Cash\nAmount AED 48.90\nVAT Amount 2.33"""
    assert extract_invoice_fields(text)["invoice_number_candidate"] is None

def test_later_numeric_invoice_number_wins_over_order_noise():
    text = """Tax Invoice\nInvoice No. Order\nInvoice No. 7012307583\nPayment Type :01-Cash"""
    assert extract_invoice_fields(text)["invoice_number_candidate"] == "7012307583"

def test_credit_note_and_reference_numbers_are_separate():
    text = """Tax Credit Note\nTax Credit Note No. : 6006280000062605251539\nOrder Date : 25-May-2026\nTax Credit Note Date : 25-May-2026\nRef. Inv. No. : 6006200104142605251535"""
    fields = extract_invoice_fields(text)
    assert fields["document_type_candidate"] == "TAX_CREDIT_NOTE"
    assert fields["invoice_number_candidate"] == "6006280000062605251539"
    assert fields["reference_invoice_number_candidate"] == "6006200104142605251535"

def test_ocr_dpi_is_550():
    assert OCR_DPI == 550
