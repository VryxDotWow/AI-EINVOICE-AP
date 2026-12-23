from __future__ import annotations

from typing import Any


def calculate_financial_totals(values: dict[str, Any], pending: dict[str, Any]) -> dict[str, Any]:
    """Apply pending figures exactly once, then calculate net values.

    `values` contains approved/processed figures. `pending` contains only
    PENDING_REVIEW intake figures. Inputs are copied; caller dictionaries are
    not mutated.
    """
    result = dict(values)
    p = {key: float(pending.get(key) or 0) for key in (
        "pending_purchase_net", "pending_invoice_vat", "pending_purchase_total",
        "pending_return_net", "pending_return_vat", "pending_return_total",
    )}

    approved_invoice_vat = float(result.get("invoice_vat") or 0)
    approved_return_vat = float(result.get("return_vat") or 0)
    approved_purchase_net = float(result.get("purchase_net") or 0)
    approved_return_net = float(result.get("return_net") or 0)
    approved_purchase_total = float(result.get("purchase_total") or 0)
    approved_return_total = float(result.get("return_total") or 0)

    result["approved_input_vat"] = approved_invoice_vat
    result["pending_input_vat"] = p["pending_invoice_vat"]
    result["invoice_vat"] = approved_invoice_vat + p["pending_invoice_vat"]
    result["return_vat"] = approved_return_vat + p["pending_return_vat"]
    result["purchase_net"] = approved_purchase_net + p["pending_purchase_net"]
    result["return_net"] = approved_return_net + p["pending_return_net"]
    result["purchase_total"] = approved_purchase_total + p["pending_purchase_total"]
    result["return_total"] = approved_return_total + p["pending_return_total"]

    # Register-level totals are the same approved + pending aggregates,
    # not a second addition of pending rows.
    result["all_purchase_total"] = result["purchase_total"]
    result["all_return_total"] = result["return_total"]
    result["all_net_ap"] = result["all_purchase_total"] - result["all_return_total"]

    # Net values are calculated only after pending and return amounts are included.
    result["net_vat"] = result["invoice_vat"] - result["return_vat"]
    result["net_ap"] = result["purchase_total"] - result["return_total"]
    result["net_purchase_amount"] = result["purchase_net"] - result["return_net"]
    return result


def validate_financial_totals(values: dict[str, Any], tolerance: float = 0.01) -> list[str]:
    """Return reconciliation failures without changing or blocking dashboard data."""
    errors: list[str] = []
    checks = (
        ("Net VAT", float(values.get("net_vat") or 0),
         float(values.get("invoice_vat") or 0) - float(values.get("return_vat") or 0)),
        ("Net AP", float(values.get("net_ap") or 0),
         float(values.get("purchase_total") or 0) - float(values.get("return_total") or 0)),
        ("All Net AP", float(values.get("all_net_ap") or 0),
         float(values.get("all_purchase_total") or 0) - float(values.get("all_return_total") or 0)),
    )
    for label, actual, expected in checks:
        if abs(actual - expected) > tolerance:
            errors.append(f"{label} reconciliation failed: {actual:.2f} != {expected:.2f}")
    return errors
