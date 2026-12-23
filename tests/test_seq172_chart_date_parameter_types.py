from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

def test_chart_date_null_parameters_are_explicitly_typed():
    source = (ROOT / "backend" / "ap_repositories.py").read_text(encoding="utf-8")
    assert "(%s::date IS NULL OR COALESCE(s.invoice_date,s.uploaded_at::date)>=%s::date)" in source
    assert "(%s::date IS NULL OR COALESCE(s.invoice_date,s.uploaded_at::date)<=%s::date)" in source
    assert "(%s::date IS NULL OR record_date >= %s::date)" in source
    assert "(%s::date IS NULL OR record_date <= %s::date)" in source

def test_chart_queries_bind_nine_parameters_each():
    source = (ROOT / "backend" / "ap_repositories.py").read_text(encoding="utf-8")
    assert "(period, period, period, period, period,\n             date_from, date_from, date_to, date_to)" in source
    assert "(period, period, period, period, period, date_from, date_from, date_to, date_to)" in source

def test_build_verifies_chart_repository_source():
    app = (ROOT / "backend" / "ap_app.py").read_text(encoding="utf-8")
    verifier = (ROOT / "scripts" / "verify_ap_backend.ps1").read_text(encoding="utf-8")
    batch = (ROOT / "START_AP.bat").read_text(encoding="utf-8")
    assert 'SEQ178_RECENT_INVOICES_UI_REFINEMENT' in app and 'SEQ178_RECENT_INVOICES_UI_REFINEMENT' in batch
    assert 'chart_source_sha256' in app and 'chart_source_sha256' in verifier
