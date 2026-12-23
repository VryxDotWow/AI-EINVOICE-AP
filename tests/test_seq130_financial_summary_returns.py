from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / 'frontend' / 'index.html').read_text(encoding='utf-8')
APP = (ROOT / 'backend' / 'ap_app.py').read_text(encoding='utf-8')


def test_financial_summary_returns_column_is_present():
    assert '>Returns</th>' in HTML
    assert 'id="fsAllReturns"' in HTML


def test_summary_and_pie_use_the_same_postgresql_returns_endpoint():
    assert "const returnsData=await api('/api/dashboard/amount-returns')" in HTML
    assert "const totals=data.amount_returns||{}" in HTML
    assert "set('fsAllReturns',money(returnsData.total_returns))" in HTML
    assert '@app.get("/api/dashboard/amount-returns")' in APP


def test_pending_and_approved_returns_are_not_fabricated():
    assert "set('fsPendingReturns','—')" in HTML
    assert "set('fsApprovedReturns','—')" in HTML


def test_returns_display_does_not_rewrite_negative_database_values():
    route = APP.split('@app.get("/api/dashboard/amount-returns")', 1)[1].split('@app.get("/api/dashboard/charts")', 1)[0]
    assert 'ABS(SUM(total_amount)' in route
    assert 'UPDATE public.AP_INVOICE_SUMMARY' not in route


def test_txt_first_upload_and_sql_excel_pipeline_are_not_replaced():
    # This dashboard-only patch deliberately ships no OCR worker, document processor, or accounting export code.
    assert not (ROOT / 'backend' / 'ap_worker.py').exists()
    assert not (ROOT / 'backend' / 'ap_document_processor.py').exists()
    assert not (ROOT / 'backend' / 'ap_accounting_exports.py').exists()



def test_chart_endpoint_uses_one_postgresql_statement_for_all_chart_payloads():
    route = APP.split('@app.get("/api/dashboard/charts")', 1)[1].split('@app.get("/api/invoices")', 1)[0]
    assert "WITH active AS" in route
    assert "'vat_recorded'" in route and "'no_vat'" in route and "'duplicates'" in route
    assert '"monthly_spend"' in route and '"amount_returns"' in route
    assert "generate_series" in route and "eligible AS" in route


def test_chart_financial_totals_exclude_deleted_duplicate_and_rejected_records():
    route = APP.split('@app.get("/api/dashboard/charts")', 1)[1].split('@app.get("/api/invoices")', 1)[0]
    assert "COALESCE(deleted_flag, 'N') <> 'X'" in route
    assert "WHERE NOT is_duplicate AND NOT is_rejected" in route


def test_frontend_renders_all_charts_from_single_chart_payload():
    chart_fn = HTML.split('async function loadDashboardCharts(){', 1)[1].split('async function loadDashboardSummary(){', 1)[0]
    assert "const data=await api('/api/dashboard/charts')" in chart_fn
    assert "const totals=data.amount_returns||{}" in chart_fn
    assert "api('/api/dashboard/amount-returns')" not in chart_fn


def test_summary_and_all_charts_refresh_together_every_five_seconds():
    assert 'async function refreshDashboardRealtime()' in HTML
    assert 'await Promise.all([loadDashboardSummary(),loadDashboardCharts()])' in HTML
    assert 'setInterval(refreshDashboardRealtime,5000)' in HTML
    assert 'setInterval(loadDashboardCharts,15000)' not in HTML
    assert 'setInterval(loadDashboardSummary,15000)' not in HTML


def test_refresh_guard_prevents_overlapping_dashboard_refreshes():
    assert 'if(dashboardRefreshInFlight)return;' in HTML
    assert 'dashboardRefreshInFlight=true;' in HTML
    assert 'dashboardRefreshInFlight=false;' in HTML
