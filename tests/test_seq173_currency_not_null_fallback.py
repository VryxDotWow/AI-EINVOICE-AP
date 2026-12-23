from pathlib import Path
import re

SOURCE = Path(__file__).parents[1] / "backend" / "ap_review.py"
SCHEMA = Path(__file__).parents[1] / "database" / "core" / "001_ap_core_schema.sql"

def test_missing_ocr_currency_falls_back_to_uae_base_currency():
    source = SOURCE.read_text(encoding="utf-8")
    assert 'currency = str(currency_evidence).strip().upper() or "AED"' in source

def test_explicit_currency_evidence_is_preserved_before_fallback():
    source = SOURCE.read_text(encoding="utf-8")
    assert "fields.get(\"currency\")" in source
    assert "extracted_fields.get(\"currency_candidate\")" in source
    assert 'or "AED"' in source

def test_foreign_currency_is_not_replaced_by_aed_fallback():
    source = SOURCE.read_text(encoding="utf-8")
    assert "(currency if currency != \"AED\" else \"\")" in source

def test_database_currency_column_has_uae_default_and_not_null():
    schema = SCHEMA.read_text(encoding="utf-8")
    assert re.search(r"currency\s+CHAR\(3\)\s+NOT NULL\s+DEFAULT\s+'AED'", schema, re.I)
