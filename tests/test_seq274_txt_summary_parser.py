from pathlib import Path
import importlib.util

MODULE = Path(__file__).resolve().parents[1] / "backend" / "ap_document_processor.py"
SPEC = importlib.util.spec_from_file_location("vryx_ap_document_processor_test", MODULE)
processor = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(processor)


def fields(text):
    return processor.extract_invoice_fields(text)


def test_saved_invoice_1006_txt_extracts_all_numeric_summary_fields():
    txt_path = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "invoice_1006_ABC_Company.txt"
    result = fields(txt_path.read_text(encoding="utf-8"))
    assert result["net_amount_candidate"] == 6000.0
    assert result["vat_amount_candidate"] == 300.0
    assert result["total_amount_candidate"] == 6300.0
    assert result["vat_rate_percent_candidate"] == 5.0


def test_flattened_summary_with_comma_thousands_separators():
    result = fields("SUBTOTAL AED 12,345.67 VAT (5%) AED 617.28 TOTAL AED 12,962.95")
    assert result["net_amount_candidate"] == 12345.67
    assert result["vat_amount_candidate"] == 617.28
    assert result["total_amount_candidate"] == 12962.95
    assert result["vat_rate_percent_candidate"] == 5.0


def test_summary_values_split_across_lines():
    result = fields("SUBTOTAL AED 100.00\nVAT (5%) AED 5.00\nTOTAL AED 105.00")
    assert result["net_amount_candidate"] == 100.0
    assert result["vat_amount_candidate"] == 5.0
    assert result["total_amount_candidate"] == 105.0


def test_existing_explicit_total_and_vat_patterns_take_priority():
    result = fields("Grand Total AED 210.00\nVAT Amount AED 10.00\nSUBTOTAL AED 200.00")
    assert result["total_amount_candidate"] == 210.0
    assert result["vat_amount_candidate"] == 10.0
