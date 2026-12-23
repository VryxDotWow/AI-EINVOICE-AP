from backend.ap_document_processor import extract_invoice_fields
from backend.ap_accounting_exports import validate_extracted_accounting
from pathlib import Path


REFUND_TEXT = '''MAJID AL FUTTAIM HYPERMARKETS LLC
TAX CREDIT NOTE
Reason : Customer Request
Invoice Date : 28-11-2026
Payment Type : 01-Cash
Share Card Number : *********98962
Total Amount Incl. VAT: AED -33.00
VAT %   Amount Excl. VAT   VAT Amount
5%      -31.43             -1.57
Amount : AED -33.00
'''


def test_credit_note_keeps_negative_net_vat_and_gross():
    fields = extract_invoice_fields(REFUND_TEXT)
    assert fields['document_type_candidate'] == 'TAX_CREDIT_NOTE'
    assert fields['net_amount_candidate'] == -31.43
    assert fields['vat_amount_candidate'] == -1.57
    assert fields['total_amount_candidate'] == -33.00


def test_01_cash_with_populated_share_card_number_maps_to_debit_card():
    fields = extract_invoice_fields(REFUND_TEXT)
    assert fields['payment_method_text_candidate'] == 'DEBIT CARD'
    assert fields['payment_category_candidate'] == 'Cash in Bank'
    assert fields['payment_review_required'] is False


def test_credit_note_negative_values_pass_accounting_validation():
    class FakeConn:
        def execute(self, *args, **kwargs):
            class Result:
                def fetchone(self):
                    return None
            return Result()

    result = {'fields': extract_invoice_fields(REFUND_TEXT), 'items': []}
    issues = validate_extracted_accounting(FakeConn(), 'intake-test', result)
    assert not any('cannot be negative' in issue for issue in issues)
    assert not any('Totals do not balance' in issue for issue in issues)
    assert not any('VAT amount does not agree' in issue for issue in issues)


def test_dashboard_summary_does_not_clamp_negative_credit_note_values_to_zero():
    source = Path('backend/ap_repositories.py').read_text(encoding='utf-8')
    assert 'GREATEST(COALESCE(total_amount,0)-COALESCE(vat_amount,0),0)' not in source
    assert 'GREATEST(total_amount - net_amount, 0)' not in source
