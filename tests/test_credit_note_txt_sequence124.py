from backend.ap_document_processor import extract_invoice_fields, build_extraction_result

CREDIT_NOTE_TXT = '''Majid Al Futtaim Hypermarkets LLC
TRN 100025416700003
Tax Credit Note
Tax Credit Note No.
Order Date
Tax Credit Note Date
Ref. Inv No.
Reason
: 6006280000062605251539
: 25-May-2026
: 25-May-2026
: 6006200104142605251535
: Customer Request
PLASTIC FOOD CONTA
Barcode: 695344051247
-1.0
33.00
31.43
-31.43
5.00
-1.57
-33.00
Total Amount Incl. VAT AED -33.00
Original invoice amount excl VAT 40.71
Total corrected excl VAT 9.28
Total refund excl VAT 31.43
VAT summary:
5%
-31.43
-1.57
Payment Type
: 01-Cash
Amount
: AED -33.00
'''

def test_credit_note_number_reference_and_signed_amounts():
    f = extract_invoice_fields(CREDIT_NOTE_TXT)
    assert f['document_type_candidate'] == 'TAX_CREDIT_NOTE'
    assert f['invoice_number_candidate'] == '6006280000062605251539'
    assert f['original_invoice_reference_number_candidate'] == '6006200104142605251535'
    assert f['invoice_date_candidate'] == '25-May-2026'
    assert f['net_amount_candidate'] == -31.43
    assert f['vat_amount_candidate'] == -1.57
    assert f['total_amount_candidate'] == -33.0
    assert f['financial_validation_status'] == 'BALANCED'

def test_credit_note_csv_xlsx_result_fields_are_from_txt():
    result = build_extraction_result(CREDIT_NOTE_TXT, 'TXT')
    assert result['fields']['original_invoice_reference_number_candidate'] == '6006200104142605251535'
    assert result['fields']['total_amount_candidate'] == -33.0
