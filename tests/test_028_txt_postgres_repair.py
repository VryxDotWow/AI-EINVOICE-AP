import re
from backend.ap_document_processor import extract_invoice_fields

def test_retail_invoice_number_and_amounts_from_txt():
    txt = """
    NEW WEST ZONE SUPERMARKET (LLC)
    TAX INVOICE
    Invoice No
    012307583
    Invoice Date
    11/11/2026
    Taxable Amt 16.90
    VAT Amount 0.85
    Total Amount Incl. VAT 17.75
    AED
    """
    result = extract_invoice_fields(txt)
    assert result["invoice_number_candidate"] == "012307583"
    assert result["net_amount_candidate"] == 16.90
    assert result["vat_amount_candidate"] == 0.85
    assert result["total_amount_candidate"] == 17.75

def test_txt_is_the_parser_input_contract():
    # Worker stage 2 explicitly reads the persisted TXT artifact before parsing.
    from pathlib import Path
    worker = Path("backend/ap_worker.py").read_text(encoding="utf-8")
    assert 'txt_path.read_text(encoding="utf-8")' in worker
    assert "build_extraction_result(text" in worker

def test_approval_route_is_enabled():
    from pathlib import Path
    api = Path("backend/ap_intake_api.py").read_text(encoding="utf-8")
    assert "def approve_upload(uid):" in api
    assert "approve_intake(uid, fields)" in api
    assert "501" not in api[api.find('def approve_upload'):api.find('def reject_upload')]
