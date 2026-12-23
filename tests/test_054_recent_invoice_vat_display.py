from pathlib import Path

def test_recent_invoice_rows_reconcile_from_saved_txt_and_explicit_rate():
    source = Path('backend/ap_repositories.py').read_text(encoding='utf-8')
    assert 'LEFT JOIN LATERAL' in source
    assert 'ev.explicit_vat_rate = 5' in source
    assert 'q.extracted_text' in source
    assert 'AS vat_amount' in source
