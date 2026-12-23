from pathlib import Path

REPO = Path(__file__).resolve().parents[1] / "backend" / "ap_repositories.py"
SQL = REPO.read_text(encoding="utf-8")


def test_recent_invoice_legacy_credit_note_moves_net_out_of_vat():
    assert "THEN s.vat_amount" in SQL
    assert "THEN s.total_amount-s.vat_amount" in SQL
    assert "AS display_subtotal" in SQL
    assert "AS display_vat_amount" in SQL


def test_financial_charts_use_same_legacy_credit_note_mapping():
    assert "THEN COALESCE(s.vat_amount,0)::numeric" in SQL
    assert "THEN (COALESCE(s.total_amount,0)-COALESCE(s.vat_amount,0))::numeric" in SQL


def test_dashboard_summary_uses_credit_note_line_items_and_legacy_fallback():
    assert "THEN li.return_net" in SQL
    assert "THEN li.return_vat" in SQL
    assert "THEN li.return_total" in SQL


def test_legacy_fallback_only_applies_to_credit_notes_without_line_items():
    assert SQL.count("COALESCE(li.item_count,0)=0") >= 3
    assert SQL.count("COALESCE(s.subtotal,0)=0") >= 3
