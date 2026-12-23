from backend.ap_document_processor import extract_invoice_fields


def test_garbled_supplier_header_is_not_guessed_from_footer_domain():
    # Represents the saved TXT after thermal-receipt OCR: logo/header is noise,
    # but the printed merchant URL and POS tax summary remain readable.
    text = '''Catn o53S
TAX INVOICE
Fairy Dishwash Original 400ml 9.75
Total 9.75
Items : 1
CASH AED 10.00
CASH Change 0.25
Tax% VAT% BeforeVAT Incl.VAT VAT
S2 5 9.29 9.75 0.46
Served by: Yougenait Lepcha
Date Time Store POS Receipt
14-11-2026 20:49:57 2262 4 241426
Shop online at www.luluhypermarket.com
'''
    fields = extract_invoice_fields(text)
    # Supplier must come from the printed masthead; do not infer it from a footer URL.
    assert fields['supplier_name_candidate'] is None
    assert fields['invoice_number_candidate'] == '241426'
    assert fields['invoice_date_candidate'] == '14-11-2026'
    assert fields['net_amount_candidate'] == 9.29
    assert fields['vat_amount_candidate'] == 0.46
    assert fields['total_amount_candidate'] == 9.75


def test_receipt_number_is_not_used_as_amount_when_tax_summary_is_unreadable():
    text = '''Catn o53S
Date Time Store POS Receipt
14-11-2026 20:49:57 2262 4 241426
'''
    fields = extract_invoice_fields(text)
    assert fields['invoice_number_candidate'] == '241426'
    assert fields['invoice_date_candidate'] == '14-11-2026'
    assert fields['total_amount_candidate'] is None
    assert fields['vat_amount_candidate'] is None
    assert fields['supplier_name_candidate'] is None
