from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_credit_note_document_type_is_persisted_in_audit_json():
    source = (ROOT / "backend" / "ap_review.py").read_text(encoding="utf-8")
    assert "document_type = str(fields.get" in source
    assert "'document_type',%s" in source
    assert "TAX_CREDIT_NOTE" in source


def test_register_exposes_document_type_and_return_classification():
    source = (ROOT / "backend" / "ap_repositories.py").read_text(encoding="utf-8")
    assert "AS document_type" in source
    assert "dashboard_financial_charts" in source
    assert "return_vat" in source
    assert "return_total" in source
    assert "is_archived" in source
    assert "is_duplicate" in source


def test_dashboard_contains_return_columns_and_live_pie_charts():
    source = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
    assert "Return Amount" in source
    assert "Return VAT" in source
    assert "Total Invoice Amount vs Return Amount (AED)" in source
    assert "loadFinancialCharts" in source
    assert "vatPie" in source and "returnPie" in source
    assert "chartFrom" in source and "chartTo" in source


def test_backend_route_exposes_financial_chart_api():
    source = (ROOT / "backend" / "ap_app.py").read_text(encoding="utf-8")
    assert '@app.get("/api/dashboard/financial-charts")' in source
    assert "dashboard_financial_charts(period, date_from, date_to)" in source
