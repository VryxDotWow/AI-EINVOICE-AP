from backend.graphs.ap_graph_calculations import (
    calculate_financial_totals, validate_financial_totals
)


def test_pending_and_approved_amounts_are_combined_once():
    approved = {
        "invoice_vat": 10.0, "return_vat": 2.0,
        "purchase_net": 100.0, "return_net": 20.0,
        "purchase_total": 110.0, "return_total": 22.0,
        "return_count": 1, "invoice_count": 4,
    }
    pending = {
        "pending_purchase_net": 50.0, "pending_invoice_vat": 5.0,
        "pending_purchase_total": 55.0, "pending_return_net": 5.0,
        "pending_return_vat": 0.5, "pending_return_total": 5.5,
    }
    result = calculate_financial_totals(approved, pending)

    assert result["approved_input_vat"] == 10.0
    assert result["pending_input_vat"] == 5.0
    assert result["invoice_vat"] == 15.0
    assert result["return_vat"] == 2.5
    assert result["net_vat"] == 12.5
    assert result["purchase_total"] == 165.0
    assert result["return_total"] == 27.5
    assert result["all_purchase_total"] == 165.0
    assert result["all_return_total"] == 27.5
    assert result["all_net_ap"] == 137.5
    assert result["net_ap"] == 137.5
    assert result["net_purchase_amount"] == 125.0
    assert validate_financial_totals(result) == []


def test_empty_financial_records_return_zero_totals():
    result = calculate_financial_totals({}, {})
    assert result["net_vat"] == 0
    assert result["net_ap"] == 0
    assert result["all_net_ap"] == 0


def test_inputs_are_not_mutated():
    approved = {"invoice_vat": 10, "return_vat": 1, "purchase_total": 11, "return_total": 1}
    pending = {"pending_invoice_vat": 2, "pending_return_vat": 0.2,
               "pending_purchase_total": 3, "pending_return_total": 0.3}
    before_a, before_p = dict(approved), dict(pending)
    calculate_financial_totals(approved, pending)
    assert approved == before_a
    assert pending == before_p
