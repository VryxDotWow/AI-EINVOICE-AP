from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_dashboard_credit_note_patterns_escape_psycopg_percent_tokens():
    source = (ROOT / "backend" / "ap_repositories.py").read_text(encoding="utf-8")
    assert "q.extracted_text ILIKE '%%CREDIT NOTE%%'" in source
    assert "AND extracted_text ILIKE '%%TAX CREDIT NOTE%%'" in source
    assert "q.extracted_text ILIKE '%CREDIT NOTE%'" not in source
    assert "AND extracted_text ILIKE '%TAX CREDIT NOTE%'" not in source


def test_frontend_does_not_embed_backend_python_source():
    source = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
    assert "from __future__ import annotations" not in source
    assert "def create_manual_journal_draft(" not in source
    assert '<script id="vryx-modular-accounting-ui">' in source


def test_warning_only_purge_remains_intact():
    source = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
    backend = (ROOT / "backend" / "ap_invoice_purge.py").read_text(encoding="utf-8")
    assert "WARNING — PERMANENT DATA DELETION" in source
    assert 'confirmation:\'YES\'' in source or 'confirmation:"YES"' in source
    assert "if not ap_action_security.consume(\"purge_invoice_data\")" not in backend[
        backend.find('@app.post("/api/admin/invoice-purge/execute")'):]
