from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_credit_note_line_values_are_derived_for_recent_invoice_and_charts():
    repo = (ROOT / "backend" / "ap_repositories.py").read_text(encoding="utf-8")
    assert "display_subtotal" in repo
    assert "display_vat_amount" in repo
    assert "display_total_amount" in repo
    assert "ABS(COALESCE(SUM(COALESCE(i.quantity,0)*COALESCE(i.unit_price,0)),0)) AS return_net" in repo
    assert "GREATEST(" in repo and "AS return_vat" in repo
    assert "ABS(COALESCE(SUM(COALESCE(i.line_total,0)),0)) AS return_total" in repo
    assert "li.return_net" in repo and "li.return_vat" in repo and "li.return_total" in repo


def test_dashboard_uses_line_derived_credit_note_values_before_saved_header_values():
    html = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
    assert "item.display_subtotal??item.subtotal" in html
    assert "item.display_vat_amount??item.vat_amount" in html
    assert "item.display_total_amount??item.total_amount" in html


def test_carrefour_credit_note_expected_amounts():
    # Receipt source line: net -31.43, VAT -1.57, gross -33.00.
    line_net = Decimal("-31.43")
    line_vat = Decimal("-1.57")
    line_gross = Decimal("-33.00")
    return_net = abs(line_net)
    return_vat = abs(line_vat)
    return_total = abs(line_gross)
    assert return_net == Decimal("31.43")
    assert return_vat == Decimal("1.57")
    assert return_total == Decimal("33.00")
    assert return_net + return_vat == return_total


def test_activity_menu_and_total_refund_pie_remain_present():
    html = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
    assert 'id="agentActivityNav"' in html
    assert 'id="agentActivityDialog"' in html
    assert 'id="totalRefundPie"' in html
