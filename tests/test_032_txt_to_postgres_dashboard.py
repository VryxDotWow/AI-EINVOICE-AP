from pathlib import Path
from backend.ap_document_processor import build_extraction_result

ROOT = Path(__file__).resolve().parents[1]

def test_real_receipt_txt_maps_invoice_and_vat_totals():
    txt = (ROOT / "samples/NEW_WEST_ZONE_INVOICE_012307583.txt").read_text(encoding="utf-8")
    result = build_extraction_result(txt, "TXT")
    f = result["fields"]
    assert f["supplier_name_candidate"] == "NEW WEST ZONE SUPERMARKET (LLC)"
    assert f["supplier_trn_candidate"] == "100311953200003"
    assert f["invoice_number_candidate"] == "012307583"
    assert f["invoice_date_candidate"] == "11/11/2026"
    assert f["net_amount_candidate"] == 16.90
    assert f["vat_amount_candidate"] == 0.85
    assert f["total_amount_candidate"] == 17.75
    assert f["vat_rate_percent_candidate"] == 5.0

def test_worker_stage_two_reads_saved_txt_not_original():
    s = (ROOT / "backend/ap_worker.py").read_text(encoding="utf-8")
    assert 'text = txt_path.read_text(encoding="utf-8")' in s
    assert "build_extraction_result(text" in s
    assert "persist_extracted_accounting(conn" in s

def test_dashboard_does_not_substitute_filename_for_invoice_number():
    s = (ROOT / "frontend/index.html").read_text(encoding="utf-8")
    assert "invoice_number:f.invoice_number_candidate||'Invoice number pending'" in s
    assert "invoice_number:f.invoice_number_candidate||x.original_filename" not in s

def test_dashboard_pending_amounts_come_from_saved_extraction_result():
    s = (ROOT / "frontend/index.html").read_text(encoding="utf-8")
    assert "total_amount:f.total_amount_candidate??null" in s
    assert "vat_amount:f.vat_amount_candidate??null" in s
