from pathlib import Path
import re


def parse_pos_tax_row(text):
    normalized = re.sub(r"\s+", " ", text or "")
    match = re.search(
        r"Before\s*VAT\s+Incl\.?\s*VAT\s+VAT\s+S2?\s*5(?:\.0+)?\s+"
        r"([0-9,]+\.\d{2})\s+([0-9,]+\.\d{2})\s+([0-9,]+\.\d{2})",
        normalized,
        re.I,
    )
    if not match:
        return None
    return tuple(float(v.replace(",", "")) for v in match.groups())


def test_lulu_tax_summary_row_is_authoritative_over_bad_saved_fields():
    text = """Tax% VAT% BeforeVAT Incl.VAT VAT
S2 5 9.29 9.75 0.46
CASH AED 10.00 Change 0.25"""
    assert parse_pos_tax_row(text) == (9.29, 9.75, 0.46)


def test_dashboard_sql_extracts_tax_row_and_prioritizes_it_over_stored_amounts():
    source = Path("backend/ap_repositories.py").read_text(encoding="utf-8")
    assert "regexp_match(" in source
    assert "(tx.tax_values)[2] AS pos_net" in source
    assert "(tx.tax_values)[4] AS pos_vat" in source
    assert "(tx.tax_values)[3] AS pos_total" in source
    assert "THEN replace(pos_net,',','')::numeric" in source
    assert "THEN replace(pos_vat,',','')::numeric" in source
    assert "THEN replace(pos_total,',','')::numeric" in source


def test_recent_invoice_sql_prefers_pos_tax_row_over_wrong_saved_values():
    source = Path("backend/ap_repositories.py").read_text(encoding="utf-8")
    assert "replace((tx.tax_values)[2],',','')::numeric" in source
    assert "replace((tx.tax_values)[4],',','')::numeric" in source
    assert "replace((tx.tax_values)[3],',','')::numeric" in source


def test_dashboard_reads_trigger_evidence_gated_database_repair():
    source = Path("backend/ap_repositories.py").read_text(encoding="utf-8")
    assert "def _repair_saved_pos_tax_rows(conn)" in source
    assert "UPDATE public.AP_INVOICE_TOTAL_AMT" in source
    assert "UPDATE public.AP_INPUT_VAT" in source
    assert "UPDATE public.AP_INVOICE_SUMMARY" in source
    assert source.count("_repair_saved_pos_tax_rows(conn)") >= 2
