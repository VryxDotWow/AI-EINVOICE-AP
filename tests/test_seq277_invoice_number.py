from pathlib import Path
import importlib.util

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("vryx_invoice_number_parser", ROOT / "backend" / "ap_document_processor.py")
parser = importlib.util.module_from_spec(spec)
spec.loader.exec_module(parser)


def extract_number(text):
    return parser.extract_invoice_fields(text)["invoice_number_candidate"]


def test_tax_invoice_hash_1007_returns_only_number():
    assert extract_number("INV24.AE\nTAX INVOICE # 1007\nInvoice Date\n1-Jul-2026") == "1007"


def test_tax_invoice_hash_1006_returns_only_number():
    assert extract_number("TAX INVOICE # 1006\nInvoice Date\n1-Jul-2026") == "1006"


def test_alphanumeric_invoice_number_is_preserved():
    assert extract_number("TAX INVOICE # INV-2026-001\nInvoice Date\n1-Jul-2026") == "INV-2026-001"


def test_invoice_no_colon_and_hash_separator():
    assert extract_number("Invoice No.: # AB/2026-009\nDate\n1-Jul-2026") == "AB/2026-009"


def test_invoice_number_does_not_take_date_or_trn():
    text = "INV24.AE\nInvoice Date\n1-Jul-2026\nTRN: 343334343\nTAX INVOICE # 1007"
    assert extract_number(text) == "1007"


def test_credit_note_existing_extraction_still_runs():
    # Basic guard: invoice label extraction remains deterministic on credit-note text.
    assert extract_number("TAX INVOICE # 1006") == "1006"
