from pathlib import Path

ROOT = Path(__file__).parents[1]

def test_pending_delete_skips_hash_query_when_legacy_hash_is_missing():
    source = (ROOT / "backend" / "ap_intake.py").read_text(encoding="utf-8")
    assert 'file_hash = current.get("file_sha256")' in source
    assert 'if file_hash:' in source
    assert 'WHERE file_sha256=%s::text' in source
    assert 'purge_reversed_invoice_rows(conn, str(file_hash))' in source

def test_reversed_cleanup_returns_without_binding_missing_hash():
    source = (ROOT / "backend" / "ap_invoice_delete.py").read_text(encoding="utf-8")
    assert 'if not file_sha256:' in source
    assert 'WHERE file_sha256=%s::text' in source

def test_existing_null_exclusion_fix_is_preserved():
    source = (ROOT / "backend" / "ap_invoice_delete.py").read_text(encoding="utf-8")
    assert 'if exclude_invoice_id is None:' in source
    assert 'AND invoice_id<>%s::uuid FOR UPDATE' in source
