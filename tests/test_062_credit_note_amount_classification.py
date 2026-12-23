from decimal import Decimal
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pytest
from backend.ap_credit_notes import credit_note_totals

def test_carrefour_credit_note_uses_line_net_and_vat_not_swapped_header_values():
    items = [{
        "line_net_amount": Decimal("-31.43"),
        "vat_amount": Decimal("-1.57"),
        "line_total_incl_vat": Decimal("-33.00"),
    }]
    assert credit_note_totals(items) == (Decimal("31.43"), Decimal("1.57"), Decimal("33.00"))

def test_credit_note_rejects_incomplete_line_amounts():
    with pytest.raises(ValueError, match="requires net, VAT and gross"):
        credit_note_totals([{"line_net_amount": Decimal("-31.43"), "vat_amount": None, "line_total_incl_vat": Decimal("-33.00")}])

def test_credit_note_rejects_non_reconciling_line_amounts():
    with pytest.raises(ValueError, match="LINE MISMATCH"):
        credit_note_totals([{"line_net_amount": Decimal("-31.43"), "vat_amount": Decimal("-2.00"), "line_total_incl_vat": Decimal("-33.00")}])
