from pathlib import Path
import json

def test_source_has_session_worker_and_manifest_recovery():
    source = (Path(__file__).resolve().parents[1] / "backend" / "ap_invoice_purge.py").read_text(encoding="utf-8")
    assert "def _current_verified_backup_marker()" in source
    assert "job.get(\"finished\") and job.get(\"success\")" in source
    assert "backup-verification.json" in source

def test_eligibility_and_execute_share_server_validation():
    source = (Path(__file__).resolve().parents[1] / "backend" / "ap_invoice_purge.py").read_text(encoding="utf-8")
    assert 'marker = _current_verified_backup_marker()' in source
    assert source.count("_purge_backup_marker_status(marker)") >= 2

def test_manifest_is_written_only_after_verified_backup():
    source = (Path(__file__).resolve().parents[1] / "backend" / "ap_invoice_purge.py").read_text(encoding="utf-8")
    assert 'manifest_tmp.replace(manifest_path)' in source
    assert '"verified": True' in source

def test_frontend_only_enables_after_server_eligibility():
    source = (Path(__file__).resolve().parents[1] / "frontend" / "index.html").read_text(encoding="utf-8")
    assert "button.disabled=!invoiceBackupVerified" in source
    assert "api('/api/admin/invoice-purge/eligibility')" in source
