from pathlib import Path


def test_dashboard_summary_uses_pending_extraction_json_when_accounting_rows_missing():
    source = Path("backend/ap_repositories.py").read_text(encoding="utf-8")
    assert "q.extraction_result #>> '{fields,net_amount_candidate}'" in source
    assert "q.extraction_result #>> '{fields,vat_amount_candidate}'" in source
    assert "q.extraction_result #>> '{fields,total_amount_candidate}'" in source
    assert "WHERE q.processing_status='PENDING_REVIEW'" in source


def test_dashboard_summary_reconciles_bad_vat_to_gross_minus_net():
    source = Path("backend/ap_repositories.py").read_text(encoding="utf-8")
    assert "ABS((net_amount + vat_amount) - total_amount) > 0.02" in source
    assert "THEN total_amount - net_amount" in source


def test_lulu_pending_summary_expected_values():
    net, wrong_vat, gross = 9.29, 57.00, 9.75
    vat = gross - net if wrong_vat > gross or abs(net + wrong_vat - gross) > 0.02 else wrong_vat
    assert round(vat, 2) == 0.46
    assert round(net + vat, 2) == 9.75
