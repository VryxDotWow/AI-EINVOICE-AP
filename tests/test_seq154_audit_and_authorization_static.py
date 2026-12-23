from pathlib import Path
import hashlib
import hmac
import re

ROOT = Path(__file__).resolve().parents[1]


def test_audit_history_is_detached_not_deleted_with_invoice_or_intake():
    invoice_delete = (ROOT / 'backend' / 'ap_invoice_delete.py').read_text(encoding='utf-8')
    intake_delete = (ROOT / 'backend' / 'ap_intake.py').read_text(encoding='utf-8')
    migration = (ROOT / 'database' / 'migrations' / '154_audit_reversal_and_approval_controls.sql').read_text(encoding='utf-8')
    assert "invoice_id=NULL WHERE invoice_id=%s" in invoice_delete
    assert "intake_id=NULL WHERE intake_id=%s" in intake_delete
    assert "ap_invoice_audit_log" in invoice_delete
    assert "ap_upload_intake_audit_log" in intake_delete
    assert 'ON DELETE SET NULL' in migration


def test_password_is_server_side_hashed_and_popup_locks_background():
    security = (ROOT / 'backend' / 'ap_action_security.py').read_text(encoding='utf-8')
    html = (ROOT / 'frontend' / 'index.html').read_text(encoding='utf-8')
    salt = bytes.fromhex(re.search(r'_ACTION_PASSWORD_SALT = bytes.fromhex\("([0-9a-f]+)"\)', security).group(1))
    expected = bytes.fromhex(re.search(r'_ACTION_PASSWORD_DIGEST = bytes.fromhex\("([0-9a-f]+)"\)', security).group(1))
    actual = hashlib.pbkdf2_hmac('sha256', b'Vryx', salt, 310000)
    assert hmac.compare_digest(actual, expected)
    assert 'value="Vryx"' not in html and 'Vryx</' not in html
    assert 'setAttribute(\'inert\'' in html
    assert "event.key==='Escape'" in html
    assert 'vryxAuthOverlay' in html


def test_database_migration_is_called_by_startup_batch():
    batch = (ROOT / 'START_AP.bat').read_text(encoding='utf-8')
    initializer = (ROOT / 'scripts' / 'ap_init_database.py').read_text(encoding='utf-8')
    assert 'scripts\\ap_init_database.py' in batch
    assert '154_audit_reversal_and_approval_controls.sql' in initializer
