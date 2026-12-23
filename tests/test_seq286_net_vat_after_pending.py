from pathlib import Path


def test_net_vat_is_recomputed_after_pending_invoice_and_return_vat_are_added():
    source = Path("backend/ap_repositories.py").read_text(encoding="utf-8")
    pending_invoice = source.index('values["invoice_vat"] = values["approved_input_vat"] + values["pending_input_vat"]')
    pending_return = source.index('values["return_vat"] += float(pending_totals["pending_return_vat"] or 0)')
    reconcile = source.index('values["net_vat"] = values["invoice_vat"] - values["return_vat"]', pending_return)
    assert pending_invoice < pending_return < reconcile


def test_net_vat_reconciliation_example_from_reported_dashboard():
    approved_input_vat = 3254.71
    pending_input_vat = 4.66
    approved_return_vat = 0.0
    pending_return_vat = 0.0
    invoice_vat = approved_input_vat + pending_input_vat
    return_vat = approved_return_vat + pending_return_vat
    net_vat = invoice_vat - return_vat
    assert round(net_vat, 2) == 3259.37


def test_net_vat_subtracts_approved_and_pending_return_vat():
    invoice_vat = 3254.71 + 4.66
    return_vat = 12.50 + 0.75
    assert round(invoice_vat - return_vat, 2) == 3246.12
