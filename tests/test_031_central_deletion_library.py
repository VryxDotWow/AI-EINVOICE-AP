from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

def test_central_library_exposes_all_deletion_entry_points():
    s = (ROOT / "backend/ap_deletion.py").read_text(encoding="utf-8")
    assert "def delete_selected_upload(" in s
    assert "def delete_selected_invoice(" in s
    assert "def delete_selected(" in s
    assert "normalized == \"upload\"" in s
    assert "normalized == \"invoice\"" in s

def test_local_delete_handlers_call_central_library_only():
    s = (ROOT / "backend/ap_delete_app.py").read_text(encoding="utf-8")
    assert "from backend.ap_deletion import delete_selected_invoice, delete_selected_upload" in s
    assert "result = delete_selected_invoice(invoice_id)" in s
    assert "result = delete_selected_upload(intake_id, reason)" in s
    app = (ROOT / "backend/ap_app.py").read_text(encoding="utf-8")
    assert "register_delete_app(app)" in app
    assert "from backend.ap_invoice_delete import" not in app
    assert "clear_intake" not in app

def test_legacy_transaction_adapters_remain_available():
    intake = (ROOT / "backend/ap_intake.py").read_text(encoding="utf-8")
    invoice = (ROOT / "backend/ap_invoice_delete.py").read_text(encoding="utf-8")
    assert "def clear_intake(" in intake
    assert "def delete_invoice_record(" in invoice
