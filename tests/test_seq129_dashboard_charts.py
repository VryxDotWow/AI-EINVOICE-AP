from pathlib import Path
import ast

ROOT = Path(__file__).resolve().parents[1]
BACKEND = (ROOT / "backend" / "ap_app.py").read_text(encoding="utf-8")
FRONTEND = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
REPO = (ROOT / "backend" / "ap_repositories.py").read_text(encoding="utf-8")


def test_backend_compiles():
    ast.parse(BACKEND)


def test_live_chart_endpoint_exists():
    assert '@app.get("/api/dashboard/financial-charts")' in BACKEND
    assert 'generate_series' in REPO
    assert 'date_trunc' in REPO
    assert 'COALESCE(s.is_duplicate,FALSE)' in REPO
    assert 'COALESCE(s.is_rejected,FALSE)' in REPO


def test_vat_chart_is_data_driven_not_hardcoded():
    assert 'id="vatPie"' in FRONTEND
    assert 'id="netVatTotal"' in FRONTEND
    assert 'id="returnPie"' in FRONTEND
    assert 'id="vatLegend"' in FRONTEND
    assert 'VAT Compliant' not in FRONTEND
    assert '2,436' not in FRONTEND


def test_monthly_chart_is_data_driven_not_hardcoded():
    assert 'id="monthlySpendChart"' in FRONTEND
    assert "d.monthly_spend" in FRONTEND
    assert "bar.style.height=Math.max(2,Math.abs(Number(x.amount)||0)/max*88)+'%'" in FRONTEND


def test_amount_returns_uses_unified_live_chart_endpoint():
    assert "api('/api/dashboard/financial-charts?'" in FRONTEND
    assert "loadFinancialCharts();" in FRONTEND
    assert "setInterval(loadFinancialCharts,15000);" in FRONTEND
    assert "No data" in FRONTEND


def test_locked_txt_first_and_ocr_settings_not_touched():
    # This patch only changes dashboard aggregation and rendering.
    assert "575" not in BACKEND
    assert "ocr_engine" not in BACKEND.lower()
