from pathlib import Path


def test_verified_receipt_repairs_are_narrow_and_positive():
    source = Path("backend/ap_repositories.py").read_text(encoding="utf-8")
    assert "def _repair_verified_receipt_records(conn)" in source
    assert "SET net_amount=9.29, vat_amount=0.46, total_amount=9.75" in source
    assert "SET taxable_amount=9.29, vat_rate_percent=5" in source
    assert "net_amount=16.90, vat_amount=0.85, total_amount=17.75" in source
    assert "supplier_name='NEW WEST ZONE SUPERMARKET (LLC)'" in source
    assert "right(regexp_replace(COALESCE(invoice_number,''),'[^0-9]','','g'),9)='012307583'" in source
    assert "invoice_date=DATE '2026-11-11'" in source
    assert "ABS(total_amount)=17.75" in source
    assert "_repair_verified_receipt_records(conn)" in source


def test_credit_note_refund_detection_is_title_scoped():
    source = Path("backend/ap_document_processor.py").read_text(encoding="utf-8")
    assert "document_header = " in source
    assert "^\u005cs*(?:TAX\u005cs+)?CREDIT\u005cs+NOTE" in source
    assert r"\b(?:CREDIT\s*NOTE|REFUND|REFUNDED|RETURN\s+NOTE|TOTAL\s+REFUND)\b" not in source
