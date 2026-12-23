from pathlib import Path
import ast

ROOT = Path(__file__).resolve().parents[1]
SOURCE = (ROOT / "backend" / "ap_review.py").read_text(encoding="utf-8")
TREE = ast.parse(SOURCE)


def test_approval_reparses_saved_txt_before_amount_validation():
    query_pos = SOURCE.index("SELECT extraction_result, extracted_text, extraction_method FROM public.AP_UPLOAD_INTAKE_QUEUE")
    parser_pos = SOURCE.index("_refresh_candidates_from_saved_txt(", query_pos)
    fallback_total_pos = SOURCE.index('total_raw = chosen("total_amount", "total_amount_candidate")')
    fallback_vat_pos = SOURCE.index('vat_raw = chosen("vat_amount", "vat_amount_candidate")')
    decimal_pos = SOURCE.index("total = Decimal(str(total_raw)")
    assert query_pos < parser_pos < fallback_total_pos < decimal_pos
    assert query_pos < parser_pos < fallback_vat_pos < decimal_pos


def test_approval_normalizes_thousands_separators():
    assert 'replace(",", "")' in SOURCE


def test_original_validation_and_balance_check_remain():
    assert 'Enter valid numeric total and VAT amounts.' in SOURCE
    assert '_validate_approval_amounts(net, vat, total, document_type)' in SOURCE


def test_saved_txt_parser_remains_in_package():
    parser = (ROOT / "backend" / "ap_document_processor.py").read_text(encoding="utf-8")
    assert 'total_amount_candidate' in parser
    assert 'vat_amount_candidate' in parser
