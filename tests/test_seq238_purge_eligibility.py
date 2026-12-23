from datetime import datetime, timezone, timedelta
from pathlib import Path
import zipfile

def test_backup_marker_rejects_missing_marker(monkeypatch):
    from backend import ap_invoice_purge as m
    ok, reason = m._purge_backup_marker_status({})
    assert not ok
    assert "No verified backup" in reason

def test_backup_marker_rejects_expired_marker(monkeypatch, tmp_path):
    from backend import ap_invoice_purge as m
    marker = {
        "path": str(tmp_path),
        "combined_zip": str(tmp_path / "combined.zip"),
        "created": (datetime.now(timezone.utc) - timedelta(minutes=31)).isoformat(),
        "verified": True,
        "database": m.TARGET_DATABASE,
        "state_sha256": "irrelevant",
    }
    ok, reason = m._purge_backup_marker_status(marker)
    assert not ok
    assert "older than 30 minutes" in reason

def test_backup_marker_requires_all_files(monkeypatch, tmp_path):
    from backend import ap_invoice_purge as m
    marker = {
        "path": str(tmp_path),
        "combined_zip": str(tmp_path / "combined.zip"),
        "created": datetime.now(timezone.utc).isoformat(),
        "verified": True,
        "database": m.TARGET_DATABASE,
        "state_sha256": "irrelevant",
    }
    ok, reason = m._purge_backup_marker_status(marker)
    assert not ok
    assert "incomplete" in reason

def test_frontend_rechecks_server_eligibility():
    html = Path(__file__).resolve().parents[1] / "frontend" / "index.html"
    source = html.read_text(encoding="utf-8")
    assert "refreshInvoicePurgeEligibility" in source
    assert "await refreshInvoicePurgeEligibility();" in source
    assert "invoiceBackupVerified=false;runInvoicePurgeButton.disabled=true;invoicePurgeStatus.textContent='CHECKING BACKUP ELIGIBILITY" in source
