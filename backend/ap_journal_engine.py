from __future__ import annotations

"""VRYX AP accounting foundation.

This module deliberately provides readiness checks and deterministic journal
validation only. It does not post invoices until company COA, payment mappings,
and VAT policy are approved and the application posting route is authorized.
"""

from decimal import Decimal, ROUND_HALF_UP
from typing import Any

CENT = Decimal("0.01")


class AccountingConfigurationError(ValueError):
    pass


def money(value: Any) -> Decimal:
    try:
        return Decimal(str(value if value is not None else "0")).quantize(
            CENT, rounding=ROUND_HALF_UP
        )
    except Exception as exc:
        raise AccountingConfigurationError("An accounting amount is not numeric.") from exc


def validate_balanced_lines(lines: list[dict[str, Any]]) -> tuple[Decimal, Decimal]:
    if len(lines) < 2:
        raise AccountingConfigurationError("A journal requires at least two lines.")
    debit = Decimal("0.00")
    credit = Decimal("0.00")
    for line in lines:
        dr = money(line.get("debit"))
        cr = money(line.get("credit"))
        if dr < 0 or cr < 0 or (dr > 0 and cr > 0) or (dr == 0 and cr == 0):
            raise AccountingConfigurationError("Each journal line must have either a positive debit or a positive credit.")
        if not line.get("account_code") or not line.get("account_name"):
            raise AccountingConfigurationError("Every journal line requires a configured account code and name.")
        debit += dr
        credit += cr
    if debit <= 0 or debit != credit:
        raise AccountingConfigurationError(
            f"Journal is not balanced: debit {debit:.2f}, credit {credit:.2f}."
        )
    return debit, credit


def _approved_config(conn, key: str) -> dict[str, Any]:
    row = conn.execute(
        """SELECT config_value,approval_status
           FROM public.AP_ACCOUNTING_RULE_CONFIG WHERE config_key=%s""",
        (key,),
    ).fetchone()
    if not row or row.get("approval_status") != "APPROVED":
        raise AccountingConfigurationError(
            f"Accounting configuration '{key}' is not approved. Posting is blocked."
        )
    value = row.get("config_value") or {}
    if not isinstance(value, dict) or not value:
        raise AccountingConfigurationError(
            f"Accounting configuration '{key}' is empty. Posting is blocked."
        )
    return value


def check_invoice_accounting_readiness(conn, invoice_id: str) -> dict[str, Any]:
    """Return blockers for a single approved invoice; never changes records."""
    invoice = conn.execute(
        """SELECT invoice_id,supplier_name,supplier_trn,invoice_number,invoice_date,
                  transaction_date,currency,subtotal,vat_amount,total_amount,
                  processing_status,approval_status,is_posted,is_duplicate,
                  payment_method_text,payment_category,payment_status,
                  payment_evidence_text,payment_review_required
           FROM public.AP_INVOICE_SUMMARY WHERE invoice_id=%s""",
        (invoice_id,),
    ).fetchone()
    if not invoice:
        raise AccountingConfigurationError("Invoice was not found.")
    if invoice.get("approval_status") != "APPROVED":
        raise AccountingConfigurationError("Only approved invoices can enter accounting posting.")
    if invoice.get("is_posted"):
        raise AccountingConfigurationError("This invoice is already posted. Duplicate posting is prohibited.")
    if invoice.get("is_duplicate"):
        raise AccountingConfigurationError("Duplicate invoices cannot be posted.")
    if invoice.get("processing_status") != "PROCESSED":
        raise AccountingConfigurationError("Invoice extraction/review status is not PROCESSED.")

    coa = _approved_config(conn, "COMPANY_COA")
    vat_policy = _approved_config(conn, "VAT_RECOVERY_POLICY")
    posting_policy = _approved_config(conn, "POSTING_POLICY")

    items = conn.execute(
        """SELECT invoice_item_id,item_description,quantity,unit_price,vat_rate,
                  vat_amount,line_total,gl_code,gl_description,gl_approval_status
           FROM public.AP_INVOICE_ITEMS WHERE invoice_id=%s
           ORDER BY created_at,invoice_item_id""",
        (invoice_id,),
    ).fetchall()
    if not items:
        raise AccountingConfigurationError("No invoice line items are available for account-by-account posting.")

    missing_gl = [
        str(item.get("item_description") or item.get("invoice_item_id"))
        for item in items
        if not item.get("gl_code") or item.get("gl_approval_status") != "APPROVED"
    ]
    if missing_gl:
        raise AccountingConfigurationError(
            "Every expense line requires an approved GL code. Unmapped lines: "
            + "; ".join(missing_gl[:8])
        )

    payment_category = str(invoice.get("payment_category") or "UNKNOWN")
    payment_status = str(invoice.get("payment_status") or "NOT_VERIFIED").upper()
    evidence = str(invoice.get("payment_evidence_text") or "").strip()
    if invoice.get("payment_review_required"):
        raise AccountingConfigurationError("Payment evidence is flagged for review.")
    if payment_status not in {"UNPAID", "NOT_PAID", "OUTSTANDING"} and not evidence:
        raise AccountingConfigurationError("Payment evidence is missing; payment settlement account cannot be inferred.")
    if payment_category == "UNKNOWN" and payment_status not in {"UNPAID", "NOT_PAID", "OUTSTANDING"}:
        raise AccountingConfigurationError("Payment method is unknown; posting is blocked.")

    account_rows = conn.execute(
        """SELECT account_code,account_name,account_type,is_active
           FROM public.AP_GL_ACCOUNT_MASTER WHERE is_active=TRUE"""
    ).fetchall()
    accounts = {str(row["account_code"]): dict(row) for row in account_rows}
    for item in items:
        if str(item["gl_code"]) not in accounts:
            raise AccountingConfigurationError(
                f"GL account {item['gl_code']} for '{item['item_description']}' is not configured and active."
            )

    # Require explicit VAT policy by rate; never assume that invoice VAT is recoverable.
    vat_rates = sorted({str(item.get("vat_rate") if item.get("vat_rate") is not None else "UNSPECIFIED") for item in items})
    configured_rates = vat_policy.get("rates", {})
    missing_vat = [rate for rate in vat_rates if rate not in configured_rates]
    if missing_vat:
        raise AccountingConfigurationError(
            "VAT recovery policy is missing approved treatment for rate(s): " + ", ".join(missing_vat)
        )

    settlement_key = "AP_UNPAID" if payment_status in {"UNPAID", "NOT_PAID", "OUTSTANDING"} else payment_category
    settlement = conn.execute(
        """SELECT m.account_code,a.account_name,a.account_type
           FROM public.AP_PAYMENT_ACCOUNT_MAP m
           JOIN public.AP_GL_ACCOUNT_MASTER a ON a.account_code=m.account_code
           WHERE m.payment_category=%s AND m.is_active=TRUE AND a.is_active=TRUE""",
        (settlement_key,),
    ).fetchone()
    if not settlement:
        raise AccountingConfigurationError(
            f"No approved settlement account mapping exists for '{settlement_key}'."
        )

    return {
        "invoice": dict(invoice),
        "items": [dict(item) for item in items],
        "accounts": accounts,
        "vat_policy": vat_policy,
        "coa": coa,
        "posting_policy": posting_policy,
        "settlement": dict(settlement),
        "status": "READY_FOR_JOURNAL_PREVIEW",
        "posting_enabled": False,
        "message": "Readiness checks passed. Final posting remains disabled until the reviewed posting workflow is installed and separately authorized.",
    }
