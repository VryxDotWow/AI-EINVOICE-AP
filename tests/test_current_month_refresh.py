from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

def test_financial_summary_is_limited_to_current_invoice_month():
    source = (ROOT / "backend" / "ap_repositories.py").read_text()
    assert "invoice_date >= date_trunc('month', CURRENT_DATE)::date" in source
    assert "invoice_date < (date_trunc('month', CURRENT_DATE) + INTERVAL '1 month')::date" in source

def test_refresh_button_calls_fresh_summary_endpoint():
    html = (ROOT / "frontend" / "index.html").read_text()
    assert 'id="refreshFinancialSummary"' in html
    assert "loadDashboardSummary({manual:true})" in html
    assert "cache:'no-store'" in html
    assert "_refresh='+Date.now()" in html
