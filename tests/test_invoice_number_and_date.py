import importlib.util
from pathlib import Path

MODULE = Path(__file__).parents[1] / "backend" / "ap_document_processor.py"
spec = importlib.util.spec_from_file_location("ap_document_processor", MODULE)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

def test_order_is_not_invoice_number_or_invoice_date():
    fields = mod.extract_invoice_fields(
        "Tax Invoice\nInvoice No.\nOrder\nOrder Date: 01 Dec 2026\nAmount AED 48.90"
    )
    assert fields["invoice_number_candidate"] is None
    assert fields["invoice_date_candidate"] is None

def test_explicit_invoice_number_and_date():
    fields = mod.extract_invoice_fields(
        "Tax Invoice\nInvoice No.: 7012307583\nInvoice Date: 27 Nov 2026"
    )
    assert fields["invoice_number_candidate"] == "7012307583"
    assert fields["invoice_date_candidate"] == "27 Nov 2026"

def test_split_line_invoice_date():
    fields = mod.extract_invoice_fields(
        "Tax Invoice\nInvoice No.\n7012307583\nInvoice Date\n27 Nov 2026"
    )
    assert fields["invoice_date_candidate"] == "27 Nov 2026"

def test_credit_note_date_not_order_date():
    fields = mod.extract_invoice_fields(
        "Tax Credit Note\nTax Credit Note No.: 6006280000062605251539\n"
        "Order Date: 25-May-2026\nTax Credit Note Date: 25-May-2026\n"
        "Ref. Inv. No.: 6006200104142605251535"
    )
    assert fields["invoice_number_candidate"] == "6006280000062605251539"
    assert fields["reference_invoice_number_candidate"] == "6006200104142605251535"
    assert fields["invoice_date_candidate"] == "25-May-2026"

def test_ocr_is_fixed_at_550_dpi():
    assert mod.OCR_DPI == 550
