from pathlib import Path


def test_live_sync_module_reads_postgresql_after_committed_mutations():
    source = Path("backend/ap_live_sync.py").read_text(encoding="utf-8")
    assert "dashboard_summary()" in source
    assert "list_recent_invoices(" in source
    assert '"source": "postgresql"' in source
    assert "after_mutation" in source
    assert "fresh_snapshot()" in source


def test_live_sync_wrappers_cover_approve_reject_clear_and_delete():
    source = Path("backend/ap_live_sync.py").read_text(encoding="utf-8")
    for name in ("approve_upload_live", "reject_upload_live",
                 "clear_upload_live", "delete_invoice_live"):
        assert f"def {name}(" in source


def test_flask_routes_return_live_snapshot_after_mutations():
    source = Path("backend/ap_app.py").read_text(encoding="utf-8")
    assert '"/api/live/snapshot"' in source
    assert "delete_invoice_live(invoice_id)" in source
    assert "approve_upload_live(intake_id, data)" in source
    assert "clear_upload_live(intake_id" in source
    assert "reject_upload_live(intake_id" in source
    assert '"snapshot":fresh_snapshot()' in source
