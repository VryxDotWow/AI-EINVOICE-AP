from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

def test_recent_invoice_query_reads_additional_reference_number_from_approval_audit():
    source = (ROOT / "backend" / "ap_repositories.py").read_text(encoding="utf-8")
    assert "AS additional_reference_number" in source
    assert "event_details->>'additional_reference_number'" in source

def test_approval_persists_original_invoice_reference():
    source = (ROOT / "backend" / "ap_review.py").read_text(encoding="utf-8")
    assert "additional_reference_number = str(" in source
    assert "'additional_reference_number',%s" in source
    assert "additional_reference_number)," in source

def test_recent_invoices_displays_reference_column_only_for_returns():
    source = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
    assert "<th>Addl. Ref. No.</th>" in source
    assert "isReturn?(item.additional_reference_number||'—'):'—'" in source
    assert "['additional_reference_number','Addl. Ref. No. (Original Invoice)'" in source
    assert "td.colSpan=11" in source
