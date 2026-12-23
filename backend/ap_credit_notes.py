from decimal import Decimal


def credit_note_totals(normalized_items):
    """Return positive net/VAT/gross totals from signed credit-note lines."""
    complete_lines = [x for x in normalized_items if
                      x["line_net_amount"] is not None and
                      x["vat_amount"] is not None and
                      x["line_total_incl_vat"] is not None]
    if not complete_lines or len(complete_lines) != len(normalized_items):
        raise ValueError("Credit note approval requires net, VAT and gross values for every item line.")
    net = sum((abs(x["line_net_amount"]) for x in complete_lines), Decimal("0"))
    vat = sum((abs(x["vat_amount"]) for x in complete_lines), Decimal("0"))
    total = sum((abs(x["line_total_incl_vat"]) for x in complete_lines), Decimal("0"))
    if abs((net + vat) - total) > Decimal("0.01"):
        raise ValueError(
            f"CREDIT NOTE LINE MISMATCH — REVIEW REQUIRED: Net ({net:.2f}) + VAT ({vat:.2f}) "
            f"does not equal gross ({total:.2f}). Approval is blocked."
        )
    return net, vat, total
