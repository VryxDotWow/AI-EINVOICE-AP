from pathlib import Path
from backend.ap_vat_reconciliation import reconcile_invoice_fields


def test_lulu_receipt_reconciles_from_explicit_pos_tax_row():
    text = '''Tax% VAT% BeforeVAT Incl.VAT VAT\nS2 5 9.29 9.75 0.46\nCASH AED 10.00 Change 0.25'''
    fields = {
        'net_amount_candidate': 20.00,
        'vat_amount_candidate': 0.00,
        'total_amount_candidate': 9.75,
    }
    fixed = reconcile_invoice_fields(fields, text)
    assert fixed['net_amount_candidate'] == 9.29
    assert fixed['vat_amount_candidate'] == 0.46
    assert fixed['total_amount_candidate'] == 9.75


def test_recent_invoice_query_uses_saved_txt_and_explicit_tax_rate():
    source = Path('backend/ap_repositories.py').read_text(encoding='utf-8')
    assert 'LEFT JOIN LATERAL' in source
    assert 'q.extracted_text' in source
    assert 'ev.explicit_vat_rate = 5' in source
    assert 'ROUND(COALESCE(ev.txt_total, s.total_amount)/1.05, 2)' in source


def test_financial_summary_legacy_rows_join_saved_txt_for_explicit_tax_rate():
    source = Path('backend/ap_repositories.py').read_text(encoding='utf-8')
    assert 'LEFT JOIN public.AP_UPLOAD_INTAKE_QUEUE q ON q.intake_id=t.intake_id' in source
    assert 'txt_rate_from_saved_txt' in source
    assert 'COALESCE(r.txt_vat_rate,r.txt_rate_from_saved_txt,0)=5' in source


def test_upload_api_applies_txt_reconciliation_before_returning_fields():
    source = Path('backend/ap_intake_api.py').read_text(encoding='utf-8')
    assert 'extracted_text,extraction_result' in source
    assert 'reconcile_invoice_fields(raw_fields, source_text)' in source
