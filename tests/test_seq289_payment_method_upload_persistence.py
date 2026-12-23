from pathlib import Path
import re


def test_approval_insert_persists_extracted_payment_method_column():
    source = Path("backend/ap_review.py").read_text(encoding="utf-8")
    start = source.index('INSERT INTO public.AP_INVOICE_SUMMARY')
    end = source.index('RETURNING invoice_id', start)
    statement = source[start:end]
    assert "payment_method_text,payment_method,payment_category,payment_status" in statement
    assert 'payment_method or "UNKNOWN"' in source


def test_ocr_payment_candidate_remains_unverified_until_human_confirmation():
    source = Path("backend/ap_review.py").read_text(encoding="utf-8")
    assert 'payment_status = str(fields.get("payment_status") or extracted_fields.get("payment_status_candidate") or "NOT_VERIFIED").strip().upper()' in source
    assert "payment_status,payment_method" not in source


def test_existing_txt_payment_extractor_is_used_during_field_extraction():
    source = Path("backend/ap_document_processor.py").read_text(encoding="utf-8")
    assert "payment_evidence = _extract_payment_evidence(text)" in source
    assert '"payment_method_text_candidate": method' in source
    assert '"payment_category_candidate": category' in source


def test_supplier_payment_aging_form_can_show_ocr_suggestion():
    source = Path("frontend/index.html").read_text(encoding="utf-8")
    assert "x.suggested_method" in source
    assert "OCR suggests" in source
