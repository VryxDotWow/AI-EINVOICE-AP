from pathlib import Path
import importlib.util

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("vryx_parser", ROOT / "backend" / "ap_document_processor.py")
parser = importlib.util.module_from_spec(spec)
spec.loader.exec_module(parser)


def test_invoice_1007_separated_labels_and_values():
    text = (ROOT / "tests" / "invoice_1007_saved.txt").read_text(encoding="utf-8")
    fields = parser.extract_invoice_fields(text)
    assert fields["supplier_name_candidate"] == "XYZ"
    assert fields["invoice_number_candidate"] == "1007"
    assert fields["currency_candidate"] == "AED"
    assert fields["net_amount_candidate"] == 59000.0
    assert fields["vat_amount_candidate"] == 2950.0
    assert fields["total_amount_candidate"] == 61950.0


def test_supplier_masthead_is_not_used_as_supplier():
    fields = parser.extract_invoice_fields("INV24.AE\nINVOICE SOFTWARE\nSUPPLIER\nXYZ\nAddress: Dubai\nTOTAL\nAED 105.00\nVAT\nAED 5.00")
    assert fields["supplier_name_candidate"] == "XYZ"
    assert fields["total_amount_candidate"] == 105.0
    assert fields["vat_amount_candidate"] == 5.0


def test_inline_sequence_274_invoice_1006_remains_supported():
    fields = parser.extract_invoice_fields("SUBTOTAL AED 6,000.00 VAT (5%) AED 300.00 TOTAL AED 6,300.00")
    assert fields["net_amount_candidate"] == 6000.0
    assert fields["vat_amount_candidate"] == 300.0
    assert fields["total_amount_candidate"] == 6300.0
