from pathlib import Path


def test_pending_review_intake_contributes_to_vat_and_purchase_charts():
    source = Path("backend/ap_repositories.py").read_text(encoding="utf-8")
    start = source.index("def dashboard_financial_charts(")
    end = source.find("\ndef ", start + 5)
    body = source[start:end if end != -1 else None]
    assert "pending_invoice_vat" in body
    assert "pending_return_vat" in body
    assert "pending_purchase_net" in body
    assert "pending_purchase_total" in body
    assert 'values["invoice_vat"] +=' in body
    assert 'values["purchase_total"] +=' in body
    assert "WHERE q.processing_status='PENDING_REVIEW'" in body


def test_chart_period_filter_is_applied_to_pending_review_data():
    source = Path("backend/ap_repositories.py").read_text(encoding="utf-8")
    start = source.index("def dashboard_financial_charts(")
    end = source.find("\ndef ", start + 5)
    body = source[start:end if end != -1 else None]
    assert "filtered_pending AS" in body
    assert "record_date >= %s::date" in body
    assert "record_date <= %s::date" in body
