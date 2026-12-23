from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_professional_confirmation_modal_replaces_bulk_approval_browser_confirm():
    html = (ROOT / 'frontend' / 'index.html').read_text(encoding='utf-8')
    assert 'id="vryxConfirmOverlay"' in html
    assert 'vryx-confirm-card' in html
    assert "window.VryxConfirm=vryxConfirm" in html
    assert "await vryxConfirm({title:'Confirm invoice approval'" in html
    assert 'if(!confirm(\'APPROVE AND SAVE' not in html
    assert 'Enter to confirm · ESC to cancel' in html


def test_delete_library_uses_the_same_professional_confirmation_modal():
    module = (ROOT / 'backend' / 'ap_delete_app.py').read_text(encoding='utf-8')
    assert 'global.VryxConfirm' in module
    assert 'Confirm Delete' in module


def test_invoice_approval_status_pie_is_rendered_from_postgresql_chart_data():
    html = (ROOT / 'frontend' / 'index.html').read_text(encoding='utf-8')
    repo = (ROOT / 'backend' / 'ap_repositories.py').read_text(encoding='utf-8')
    app = (ROOT / 'backend' / 'ap_app.py').read_text(encoding='utf-8')
    assert 'id="approvalStatusPie"' in html
    assert "d.status_counts?.pending" in html
    assert "d.status_counts?.approved" in html
    assert "d.status_counts?.reversed" in html
    assert 'FROM public.AP_UPLOAD_INTAKE_QUEUE q' in repo
    assert "s.approval_status='APPROVED'" in repo
    assert "s.approval_status='REVERSED'" in repo
    assert "SELECT DISTINCT ON (record_key)" in repo
    assert 'values["status_counts"]' in repo
    assert '@app.get("/api/dashboard/financial-charts")' in app


def test_invoice_amount_vs_return_amount_pie_remains_present():
    html = (ROOT / 'frontend' / 'index.html').read_text(encoding='utf-8')
    assert 'Total Invoice Amount vs Return Amount (AED)' in html
    assert "renderFinancialPie('totalRefundPie','totalRefundLegend'" in html
    assert "label:'Invoice Amount',value:d.all_purchase_total??d.purchase_total" in html
    assert "label:'Return Amount',value:d.all_return_total??d.return_total" in html
