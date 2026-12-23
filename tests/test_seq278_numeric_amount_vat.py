from pathlib import Path
import importlib.util

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("vryx_numeric_parser", ROOT / "backend" / "ap_document_processor.py")
parser = importlib.util.module_from_spec(spec)
spec.loader.exec_module(parser)


def test_currency_prefix_is_removed_and_amount_becomes_numeric():
    assert parser._amount("AED 6,300.00") == 6300.0
    assert parser._amount("DHS 1,250.50") == 1250.5
    assert parser._amount("USD 850.00") == 850.0
    assert parser._amount("VAT 5% AED 300.00") == 300.0


def test_vat_suffix_parenthesis_percent_hyphen_and_underscore_stop_amount():
    for raw in ("300.00(5%)", "300.00 (5%)", "300.00%", "300.00-5%", "300.00_5%"):
        assert parser._amount(raw) == 300.0, raw


def test_leading_negative_amount_is_preserved_for_credit_notes():
    assert parser._amount("-300.00") == -300.0


def test_invoice_1006_subtotal_vat_and_total_extract_as_numbers():
    text = (
        "INV24.AE\nTAX INVOICE # 1006\nInvoice Date 1-Jul-2026\n"
        "Currency AED\nSUBTOTAL AED 6,000.00 VAT (5%) AED 300.00 TOTAL AED 6,300.00"
    )
    fields = parser.extract_invoice_fields(text)
    assert fields["net_amount_candidate"] == 6000.0
    assert fields["vat_amount_candidate"] == 300.0
    assert fields["total_amount_candidate"] == 6300.0
    assert fields["vat_rate_percent_candidate"] == 5.0


def test_inline_vat_amount_stops_before_suffix_without_space():
    text = "SUBTOTAL AED 6,000.00 VAT AED 300.00(5%) TOTAL AED 6,300.00"
    fields = parser.extract_invoice_fields(text)
    assert fields["vat_amount_candidate"] == 300.0
    assert fields["total_amount_candidate"] == 6300.0


def test_sample_1006_supplier_trn_and_amounts_from_flattened_two_column_layout():
    text = """TAX INVOICE # 1006

INV24.AE
INVOICE SOFTWARE

Invoice Date
1-Jul-2026

Due Date
25-Dec-2026

Currency
AED

BILL TO — CLIENT

SUPPLIER

VRYX DOT WOW COMPANY
Address: Al Karama
TRN: 343334343

ABC COMPANY
Address: Al Karama
TRN: 323432455

INVOICE DETAILS
Description
Qty
Products / Services
Unit Price (AED)
1
Subtotal (AED)
6,000.00
6,000.00
VAT
300.00 (5%)
SIX THOUSAND THREE HUNDRED AED ONLY
Subtotal
AED 6,000.00
VAT (5%)
AED 300.00
TOTAL
AED 6,300.00
PAYMENT INFORMATION
Alternative Payment Method
Cash
Payment Terms
0 days
"""
    fields = parser.extract_invoice_fields(text)
    assert fields["supplier_name_candidate"] == "ABC COMPANY"
    assert fields["supplier_trn_candidate"] == "323432455"
    assert fields["invoice_number_candidate"] == "1006"
    assert fields["invoice_date_candidate"] == "1-Jul-2026"
    assert fields["currency_candidate"] == "AED"
    assert fields["net_amount_candidate"] == 6000.0
    assert fields["vat_rate_percent_candidate"] == 5.0
    assert fields["vat_amount_candidate"] == 300.0
    assert fields["total_amount_candidate"] == 6300.0
    assert fields["payment_method_text_candidate"] == "CASH"
