from __future__ import annotations

from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

PAYMENT_CATEGORIES = {
    "Cash", "Debit Card", "Credit Card", "Cash in Bank", "Check", "Others"
}


def validate_payment_aging_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """Validate user-confirmed payment and supplier-aging evidence.

    Payment method and due-date evidence are independent: either can be saved.
    Due date and outstanding amount must be supplied together. No OCR value is
    promoted automatically; this function accepts only explicit form input.
    """
    raw_method = str(payload.get("payment_category") or "").strip()
    if raw_method and raw_method not in PAYMENT_CATEGORIES:
        raise ValueError("Select a valid verified payment method.")

    raw_due = str(payload.get("due_date") or "").strip()
    raw_amount = payload.get("outstanding_amount")
    has_amount = raw_amount not in (None, "")
    if bool(raw_due) != bool(has_amount):
        raise ValueError("Supplier due date and outstanding balance must be entered together.")

    due_date = None
    outstanding = None
    if raw_due:
        try:
            due_date = date.fromisoformat(raw_due)
        except ValueError as exc:
            raise ValueError("Enter a valid supplier due date.") from exc
        try:
            outstanding = Decimal(str(raw_amount))
        except (InvalidOperation, ValueError) as exc:
            raise ValueError("Enter a valid outstanding balance.") from exc
        if not outstanding.is_finite() or outstanding < 0:
            raise ValueError("Outstanding balance cannot be negative or non-numeric.")

    note = str(payload.get("evidence_note") or "").strip()
    if len(note) > 500:
        raise ValueError("Evidence note must be 500 characters or fewer.")
    if not raw_method and due_date is None:
        raise ValueError("Enter a verified payment method or supplier aging evidence.")

    return {
        "payment_category": raw_method or None,
        "due_date": due_date,
        "outstanding_amount": outstanding,
        "evidence_note": note or None,
    }
