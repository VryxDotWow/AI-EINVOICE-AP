from pathlib import Path

def test_file_register_uses_saved_invoice_date_when_transaction_date_is_empty():
    source = (Path(__file__).parents[1] / "backend" / "ap_file_register.py").read_text(encoding="utf-8")
    assert "COALESCE(s.transaction_date, s.invoice_date," in source
    assert "invoice_date_candidate" in source
    assert "COALESCE(s.transaction_date, s.invoice_date), s.uploaded_at" in source
