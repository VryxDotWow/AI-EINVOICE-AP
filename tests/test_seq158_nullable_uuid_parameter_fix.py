from pathlib import Path


def test_approval_duplicate_query_does_not_bind_nullable_uuid_to_is_null():
    source = (Path(__file__).parents[1] / "backend" / "ap_review.py").read_text(encoding="utf-8")
    assert "(%s::uuid IS NULL OR invoice_id<>%s::uuid)" not in source
    assert "if prior_invoice_id:" in source
    assert "invoice_id<>%s::uuid" in source
    assert "lower(coalesce(supplier_name,''))=lower(%s::text)" in source
    assert "invoice_date=%s::date" in source
