from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]

def test_approval_insert_has_one_placeholder_per_bound_parameter():
    source = (ROOT / "backend" / "ap_review.py").read_text(encoding="utf-8")
    match = re.search(r"INSERT INTO public\.AP_INVOICE_SUMMARY.*?VALUES\s*(.*?)\s*RETURNING", source, re.S)
    assert match, "approval INSERT was not found"
    assert match.group(1).count("%s") == 29

def test_charts_load_on_initial_dashboard_render():
    frontend = next(p for p in (ROOT / "frontend").glob("*") if p.is_file() and "loadFinancialCharts();" in p.read_text(encoding="utf-8", errors="ignore"))
    source = frontend.read_text(encoding="utf-8")
    startup = source.rfind("renderQueue();")
    assert startup >= 0
    assert "loadFinancialCharts();" in source[startup:startup+250]

def test_approved_invoice_refreshes_recent_invoices():
    source = "\n".join(p.read_text(encoding="utf-8", errors="ignore") for p in (ROOT / "frontend").glob("*") if p.is_file())
    assert "Promise.all([loadIntakeQueue(),loadRecentInvoices(),loadDashboardSummary()])" in source

def test_action_password_is_masked_without_browser_password_field():
    source = "\n".join(p.read_text(encoding="utf-8", errors="ignore") for p in (ROOT / "frontend").glob("*") if p.is_file())
    assert 'id="vryxActionPassword" type="text"' in source
    assert "-webkit-text-security:disc" in source
