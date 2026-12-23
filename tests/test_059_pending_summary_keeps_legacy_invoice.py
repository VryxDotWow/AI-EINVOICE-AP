from pathlib import Path


def test_empty_pending_intake_does_not_suppress_registered_invoice_summary():
    source = Path('backend/ap_repositories.py').read_text(encoding='utf-8')
    start = source.index('pending_intake_raw AS (')
    end = source.index('pending_intake_values AS (', start)
    block = source[start:end]
    assert "WHERE q.processing_status='PENDING_REVIEW'" in block
    assert 't.net_amount IS NOT NULL OR t.vat_amount IS NOT NULL' in block
    assert 't.total_amount IS NOT NULL' in block
    assert 'v.vat_amount IS NOT NULL' in block
    assert 'tx.tax_values IS NOT NULL' in block


def test_summary_aggregates_both_pending_sources():
    source = Path('backend/ap_repositories.py').read_text(encoding='utf-8')
    assert '(SELECT COALESCE(SUM(net_amount),0) FROM pending_intake)+(SELECT COALESCE(SUM(net_amount),0) FROM pending_legacy)' in source
    assert '(SELECT COALESCE(SUM(vat_amount),0) FROM pending_intake)+(SELECT COALESCE(SUM(vat_amount),0) FROM pending_legacy)' in source
    assert '(SELECT COALESCE(SUM(total_amount),0) FROM pending_intake)+(SELECT COALESCE(SUM(total_amount),0) FROM pending_legacy)' in source


def test_user_verified_lulu_receipt_has_narrow_database_repair():
    source = Path('backend/ap_repositories.py').read_text(encoding='utf-8')
    assert "invoice_number='241426'" in source
    assert "supplier_name ILIKE '%Lulu%'" in source
    assert "invoice_date=DATE '2026-11-14'" in source
    assert 'SET subtotal=9.29, vat_amount=0.46, total_amount=9.75' in source
    assert 'SET net_amount=9.29, vat_amount=0.46, total_amount=9.75' in source
    assert 'SET taxable_amount=9.29, vat_rate_percent=5' in source
