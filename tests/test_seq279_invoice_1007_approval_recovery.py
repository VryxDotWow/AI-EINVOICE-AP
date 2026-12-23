from pathlib import Path
import importlib.util

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("vryx_seq279_parser", ROOT / "backend" / "ap_document_processor.py")
parser = importlib.util.module_from_spec(spec)
spec.loader.exec_module(parser)


def test_invoice_1007_recover_supplier_identity_and_numeric_totals_from_saved_txt():
    text = """INV24.AE                                                                                                  TAX INVOICE # 1007
INVOICE SOFTWARE

Invoice Date                                       Due Date                                           Currency
1-Jul-2026                                         25-Dec-2026                                        AED

 BILL TO — CLIENT                                                           SUPPLIER

 VRYX DOT WOW COMPANY                                                       XYZ
 Address: Al Karama                                                         Address: Al Sharaf DG, Dubai, UAE
 TRN: 343334343

 INVOICE DETAILS
Description                                        Qty         Unit Price (AED)              Subtotal (AED)                 VAT
Products / Services                                1           59,000.00                     59,000.00                      2,950.00

 SIXTY-ONE THOUSAND NINE HUNDRED FIFTY AED ONLY

 Subtotal                                                             AED 59,000.00
 VAT                                                                 AED 2,950.00
TOTAL                                                                                                                       AED 61,950.00

Alternative Payment Method                    Cash
"""
    fields = parser.build_extraction_result(text, "PDF_TEXT")["fields"]
    assert fields["supplier_name_candidate"] == "XYZ"
    assert fields["supplier_trn_candidate"] is None  # buyer TRN must not be copied as supplier TRN
    assert fields["invoice_number_candidate"] == "1007"
    assert fields["invoice_date_candidate"] == "1-Jul-2026"
    assert fields["currency_candidate"] == "AED"
    assert fields["net_amount_candidate"] == 59000.0
    assert fields["vat_amount_candidate"] == 2950.0
    assert fields["total_amount_candidate"] == 61950.0
    assert fields["payment_method_text_candidate"] == "CASH"


def test_approval_rebuilds_stale_empty_candidates_from_saved_txt():
    import sys, types
    from types import SimpleNamespace
    config = types.ModuleType("backend.ap_config"); config.settings = SimpleNamespace()
    db = types.ModuleType("backend.ap_db"); db.get_connection = lambda: None
    artifacts = types.ModuleType("backend.ap_artifacts")
    artifacts.write_reviewed_header_csv = lambda *a, **k: None
    artifacts.write_reviewed_items_csv = lambda *a, **k: None
    sys.modules.setdefault("backend.ap_config", config)
    sys.modules.setdefault("backend.ap_db", db)
    sys.modules.setdefault("backend.ap_artifacts", artifacts)
    from backend.ap_review import _refresh_candidates_from_saved_txt
    text = """TAX INVOICE # 1007
Invoice Date                                       Due Date                                           Currency
1-Jul-2026                                         25-Dec-2026                                        AED
BILL TO — CLIENT                                                           SUPPLIER
VRYX DOT WOW COMPANY                                                       XYZ
TRN: 343334343
Subtotal AED 59,000.00
VAT AED 2,950.00
TOTAL AED 61,950.00
"""
    stale = {"fields": {"total_amount_candidate": None, "vat_amount_candidate": None, "net_amount_candidate": None}}
    merged, fields, refreshed = _refresh_candidates_from_saved_txt(stale, text, "PDF_TEXT")
    assert refreshed is not None
    assert fields["net_amount_candidate"] == 59000.0
    assert fields["vat_amount_candidate"] == 2950.0
    assert fields["total_amount_candidate"] == 61950.0
    assert fields["supplier_name_candidate"] == "XYZ"
    assert fields["invoice_number_candidate"] == "1007"
    assert merged["fields"] is fields


def test_invoice_1006_replaces_nonempty_logo_supplier_and_zero_amount_placeholders():
    import sys, types
    from types import SimpleNamespace
    config = types.ModuleType("backend.ap_config"); config.settings = SimpleNamespace()
    db = types.ModuleType("backend.ap_db"); db.get_connection = lambda: None
    artifacts = types.ModuleType("backend.ap_artifacts")
    artifacts.write_reviewed_header_csv = lambda *a, **k: None
    artifacts.write_reviewed_items_csv = lambda *a, **k: None
    sys.modules.setdefault("backend.ap_config", config)
    sys.modules.setdefault("backend.ap_db", db)
    sys.modules.setdefault("backend.ap_artifacts", artifacts)
    from backend.ap_review import _refresh_candidates_from_saved_txt

    text = """INV24.AE                                                                                TAX INVOICE # 1006
INVOICE SOFTWARE
Invoice Date                                Due Date                                     Currency
1-Jul-2026                                  25-Dec-2026                                  AED
BILL TO — CLIENT                                                   SUPPLIER
VRYX DOT WOW COMPANY                                               ABC COMPANY
Address: Al Karama                                                 Address: Al Karama
TRN: 343334343                                                     TRN: 323432455
Description                                   Qty        Unit Price (AED)         Subtotal (AED)            VAT
Products / Services                                 1                 6,000.00                  6,000.00              300.00 (5%)
Subtotal                                            AED 6,000.00
VAT (5%)                                            AED 300.00
TOTAL                                               AED 6,300.00
Alternative Payment Method               Cash
"""
    stale = {"fields": {
        "supplier_name_candidate": "INV24.AE",
        "invoice_number_candidate": "1006",
        "invoice_date_candidate": "1-Jul-2026",
        "net_amount_candidate": 0.0,
        "vat_amount_candidate": 0.0,
        "total_amount_candidate": 0.0,
    }}
    merged, fields, refreshed = _refresh_candidates_from_saved_txt(stale, text, "PDF_TEXT")
    assert refreshed is not None
    assert fields["supplier_name_candidate"] == "ABC COMPANY"
    assert fields["net_amount_candidate"] == 6000.0
    assert fields["vat_amount_candidate"] == 300.0
    assert fields["total_amount_candidate"] == 6300.0
    assert fields["invoice_number_candidate"] == "1006"
    assert fields["invoice_date_candidate"] == "1-Jul-2026"
