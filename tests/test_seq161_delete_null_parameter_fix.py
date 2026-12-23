from pathlib import Path


def test_pending_upload_reversed_cleanup_uses_query_without_nullable_parameter():
    source = Path(__file__).parents[1] / "backend" / "ap_invoice_delete.py"
    code = source.read_text(encoding="utf-8")
    assert "if exclude_invoice_id is None:" in code
    assert "base_query + \" FOR UPDATE\"" in code
    assert "AND invoice_id<>%s::uuid FOR UPDATE" in code
    assert "(%s IS NULL OR invoice_id<>%s)" not in code


def test_registered_invoice_exclusion_is_explicitly_uuid_typed():
    source = Path(__file__).parents[1] / "backend" / "ap_invoice_delete.py"
    code = source.read_text(encoding="utf-8")
    assert "UUID(str(exclude_invoice_id))" in code
