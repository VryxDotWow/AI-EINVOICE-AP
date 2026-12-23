from pathlib import Path
from backend.ap_vat_reconciliation import reconcile_invoice_fields


def test_explicit_pos_tax_row_repairs_bad_pending_values_even_when_rate_field_missing():
    text = '''Tax% VAT% BeforeVAT Incl.VAT VAT\nS2 5 9.29 9.75 0.46'''
    fields = {
        'net_amount_candidate': 20.00,
        'vat_amount_candidate': 57.00,
        'total_amount_candidate': 9.75,
        'payment_method_text_candidate': 'CASH AED 10.00 Change 0.25',
    }
    fixed = reconcile_invoice_fields(fields, text)
    assert fixed['net_amount_candidate'] == 9.29
    assert fixed['vat_amount_candidate'] == 0.46
    assert fixed['total_amount_candidate'] == 9.75


def test_no_explicit_rate_does_not_guess():
    fields = {'net_amount_candidate': 20, 'vat_amount_candidate': 57, 'total_amount_candidate': 9.75}
    assert reconcile_invoice_fields(fields, 'Total 9.75 CASH 10.00 Change 0.25') == fields


def test_pending_summary_reads_saved_txt_for_explicit_tax_rate():
    source = Path('backend/ap_repositories.py').read_text(encoding='utf-8')
    assert 'q.extracted_text AS source_text' in source
    assert "COALESCE(source_text,'') ~*" in source
    assert 'stored_vat_rate' in source


def test_upload_queue_passes_saved_txt_to_vat_reconciliation():
    source = Path('backend/ap_intake.py').read_text(encoding='utf-8')
    assert 'extracted_text, extraction_result' in source
    assert 'reconcile_invoice_fields((result or {}).get("fields", {}), source_text)' in source
