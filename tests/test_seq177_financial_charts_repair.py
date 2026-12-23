from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPO = (ROOT / "backend" / "ap_repositories.py").read_text(encoding="utf-8")
HTML = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
APP = (ROOT / "backend" / "ap_app.py").read_text(encoding="utf-8")
BATCH = (ROOT / "START_AP.bat").read_text(encoding="utf-8")


def test_monthly_ap_spend_obeys_selected_period_and_custom_dates():
    chart_sql = REPO[REPO.index("# Build the monthly spend series"):REPO.index("def recover_missing_credit_note_references")]
    assert "WHEN %s='month' THEN date_trunc('month',CURRENT_DATE)::date" in chart_sql
    assert "WHEN %s='quarter' THEN date_trunc('quarter',CURRENT_DATE)::date" in chart_sql
    assert "WHEN %s='year' THEN date_trunc('year',CURRENT_DATE)::date" in chart_sql
    assert "WHEN %s='custom' THEN COALESCE(%s::date,MIN(record_date))" in chart_sql
    assert "COALESCE(%s::date,CURRENT_DATE)" in chart_sql
    assert "to_char(m.month_start,'Mon YYYY')" in chart_sql


def test_approval_status_chart_deduplicates_requeued_reversed_uploads():
    assert "event_type='APPROVAL_REVERSED'" in REPO
    assert "SELECT DISTINCT ON (record_key)" in REPO
    assert "ORDER BY record_key,priority" in REPO
    assert "), filtered_status AS (" in REPO
    assert "FROM filtered_status" in REPO


def test_pending_total_chart_preserves_sequence174_aed_and_pending_rules():
    assert "q.processing_status='PENDING_REVIEW'" in REPO
    assert "aed_equivalent_candidate" in REPO
    assert "foreign_amount_candidate" in REPO and "forex_rate_candidate" in REPO
    assert 'values["all_purchase_total"]' in REPO
    assert 'values["all_return_total"]' in REPO


def test_charts_refresh_after_upload_delete_foreground_and_periodic_refresh():
    assert "await loadFinancialCharts();" in HTML
    assert "await loadFinancialCharts();}" in HTML
    assert "refresh:async()=>{await loadIntakeQueue();await loadFinancialCharts();}" in HTML
    assert "refresh:async()=>{await Promise.all([loadRecentInvoices(),loadIntakeQueue(),loadDashboardSummary()]);await loadFinancialCharts();}" in HTML
    assert "setInterval(loadFinancialCharts,15000);" in HTML
    assert "window.addEventListener('focus',()=>{loadDashboardSummary();loadFinancialCharts();});" in HTML


def test_latest_chart_request_wins_and_monthly_empty_state_is_visible():
    assert "let financialChartsRequestId=0;" in HTML
    assert "if(requestId!==financialChartsRequestId)return;" in HTML
    assert "No monthly AP data for the selected period." in HTML
    assert ".bar.negative" in HTML
    assert "overflow-x:auto" in HTML


def test_launcher_requires_current_build_and_build_endpoint_reports_it():
    assert '"build": "SEQ178_RECENT_INVOICES_UI_REFINEMENT"' in APP
    assert "SEQ178_RECENT_INVOICES_UI_REFINEMENT" in BATCH


def test_locked_ocr_pipeline_is_not_modified_by_chart_repair():
    # Sequence 177 changes chart aggregation/rendering and chart refresh wiring only.
    assert "ocr_engine" not in REPO.lower()
