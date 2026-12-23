from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / 'frontend' / 'index.html').read_text(encoding='utf-8')


def test_audit_dialog_is_hidden_by_default_and_cannot_override_hidden_attribute():
    assert 'id="auditTrailDialog" class="activity-dialog" hidden' in HTML
    assert '.activity-dialog[hidden]{display:none!important;visibility:hidden!important;pointer-events:none!important}' in HTML
    assert 'if(auditDialog)auditDialog.hidden=true;' in HTML


def test_audit_dialog_only_opens_from_navigation_click():
    assert "auditNav?.addEventListener('click',async()=>{const authorized=await requestActionAuthorization('audit_view',250);if(!authorized)return;navButtons.forEach(x=>x.classList.remove('active'));auditNav.classList.add('active');auditDialog.hidden=false;loadAuditTrail();});" in HTML


def test_dashboard_summary_loader_remains_wired():
    assert "async function loadDashboardSummary(options={})" in HTML
    assert "api('/api/dashboard/summary?_refresh='+Date.now()" in HTML
    assert "loadDashboardSummary();" in HTML
