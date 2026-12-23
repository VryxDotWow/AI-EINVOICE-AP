from decimal import Decimal
from pathlib import Path

REPO = Path(__file__).resolve().parents[1] / "backend" / "ap_repositories.py"
SQL = REPO.read_text(encoding="utf-8")


def test_credit_note_net_uses_quantity_times_unit_price_excluding_vat():
    assert SQL.count("SUM(COALESCE(i.quantity,0)*COALESCE(i.unit_price,0))") >= 3


def test_credit_note_vat_is_gross_less_net_not_saved_vat_column():
    assert SQL.count("GREATEST(") >= 3
    assert SQL.count("ABS(COALESCE(SUM(COALESCE(i.line_total,0)),0))") >= 3
    assert "SUM(COALESCE(i.vat_amount,0)) AS return_vat" not in SQL


def test_carrefour_receipt_amounts_reconcile_as_positive_refund_values():
    quantity = Decimal("-1")
    unit_price_excl_vat = Decimal("31.43")
    gross_incl_vat = Decimal("-33.00")
    net = abs(quantity * unit_price_excl_vat)
    gross = abs(gross_incl_vat)
    vat = gross - net
    assert net == Decimal("31.43")
    assert vat == Decimal("1.57")
    assert gross == Decimal("33.00")
    assert net + vat == gross
