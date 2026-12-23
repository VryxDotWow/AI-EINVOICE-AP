from backend.ap_document_processor import extract_invoice_fields


def test_supplier_quality_beats_repeated_ocr_hallucination():
    text = """[OCR PROFILE: FIRST]
Ouweeecce Eet Ever Eee We Woe Ew Ec Eee Eee Eee
TAX INVOICE
Total 9.75

[OCR PROFILE: SECOND]
Lulu Hypermarket (L.L.C.)
Branch Hamriya Dubai UAE
TAX INVOICE
Total 9.75

[OCR PROFILE: THIRD]
Ouweeecce Eet Ever Eee We Woe Ew Ec Eee Eee Eee
TAX INVOICE
Total 9.75
"""
    fields = extract_invoice_fields(text)
    assert fields["supplier_name_candidate"] == "Lulu Hypermarket"


def test_supplier_reconciliation_keeps_other_extracted_fields():
    text = """[OCR PROFILE: FIRST]
Ouweeecce Eet Ever Eee We Woe Ew Ec Eee Eee Eee
Date Time Store POS Receipt
14-11-2026 20:49:57 2262 4 241426
Tax% VAT% BeforeVAT Incl.VAT VAT
S2 5 9.29 9.75 0.46

[OCR PROFILE: SECOND]
Lulu Hypermarket (L.L.C.)
Date Time Store POS Receipt
14-11-2026 20:49:57 2262 4 241426
Tax% VAT% BeforeVAT Incl.VAT VAT
S2 5 9.29 9.75 0.46
"""
    fields = extract_invoice_fields(text)
    assert fields["supplier_name_candidate"] == "Lulu Hypermarket"
    assert fields["invoice_number_candidate"] == "241426"
    assert fields["invoice_date_candidate"] == "14-11-2026"
    assert fields["net_amount_candidate"] == 9.29
    assert fields["vat_amount_candidate"] == 0.46
    assert fields["total_amount_candidate"] == 9.75
