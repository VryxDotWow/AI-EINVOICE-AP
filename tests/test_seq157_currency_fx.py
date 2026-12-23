from backend.ap_document_processor import extract_invoice_fields

def test_currency_from_saved_txt_codes():
    assert extract_invoice_fields("Tax Invoice\nTotal USD 125.00")['currency_candidate'] == 'USD'
    assert extract_invoice_fields("Tax Invoice\nTotal AED 125.00")['currency_candidate'] == 'AED'

def test_missing_currency_is_not_assumed():
    assert extract_invoice_fields("Tax Invoice\nTotal 125.00")['currency_candidate'] is None

def test_foreign_amount_is_not_converted_without_rate():
    f=extract_invoice_fields("Tax Invoice\nTotal EUR 125.00")
    assert f['foreign_amount_candidate'] == 125.0
    assert f['forex_rate_candidate'] is None
    assert f['aed_equivalent_candidate'] is None
