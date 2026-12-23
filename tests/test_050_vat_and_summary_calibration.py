from backend.ap_document_processor import extract_invoice_fields
from pathlib import Path


def test_lulu_receipt_rejects_ocr_vat_57_and_recovers_5_percent():
    txt = '''Lulu Hypermarket (L.L.C.)
TAX INVOICE
Date Time Store POS Receipt
14-11-2026 20:49:57 2262 4 241426
Total 9.75
Tax VAT BeforeVAT Incl.VAT VAT
S2 5 9.29 9.75 0.46
VAT Amount 57.00
'''
    fields = extract_invoice_fields(txt)
    assert fields['invoice_number_candidate'] == '241426'
    assert fields['invoice_date_candidate'] == '14-11-2026'
    assert fields['total_amount_candidate'] == 9.75
    assert fields['net_amount_candidate'] == 9.29
    assert fields['vat_amount_candidate'] == 0.46


def test_dashboard_summary_supports_nested_and_flat_json_fields_and_5pct_recovery():
    source = Path('backend/ap_repositories.py').read_text(encoding='utf-8')
    assert "q.extraction_result #>> '{fields,vat_rate_percent_candidate}'" in source
    assert "q.extraction_result #>> '{vat_rate_percent_candidate}'" in source
    assert "vat_rate=5" in source
    assert "ROUND(total_amount / 1.05, 2)" in source
