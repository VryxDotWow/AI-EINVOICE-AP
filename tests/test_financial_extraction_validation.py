import sys
sys.path.insert(0, 'NO-ENV- NOV 25 2026/backend')
from ap_document_processor import extract_invoice_fields, _vat_from_summary

def test_summary_vat_uses_invoice_summary_not_any_percent_row():
    text = '''Item line 5% 8.00 0.40\nVAT %\nAmount Excl. VAT\nVAT Amount\n5 %\n100.00\n5.00\nTotal Amount Incl. VAT AED 105.00'''
    assert _vat_from_summary(text) == '5.00'

def test_vat_greater_than_total_is_withheld():
    text = '''Supplier Example\nInvoice No: INV12345\nInvoice Date: 11-Nov-2026\nGrand Total AED 9.75\nVAT Amount AED 57.00'''
    result = extract_invoice_fields(text)
    assert result['total_amount_candidate'] == 9.75
    assert result['vat_amount_candidate'] is None
    assert result['financial_validation_status'] == 'REVIEW_REQUIRED'

def test_balanced_summary_is_accepted():
    text = '''Supplier Example\nInvoice No: INV12345\nInvoice Date: 11-Nov-2026\nVAT %\nAmount Excl. VAT\nVAT Amount\n5 %\n9.28\n0.47\nTotal Amount Incl. VAT AED 9.75'''
    result = extract_invoice_fields(text)
    assert result['vat_amount_candidate'] == 0.47
    assert result['net_amount_candidate'] == 9.28
    assert result['financial_validation_status'] == 'BALANCED'
