"""Post-TXT parser calibration and deterministic validation for AP invoices.

This module is deliberately downstream of OCR/TXT. It never edits the source
TXT, invokes OCR, changes image processing, or guesses missing invoice values.
"""
from __future__ import annotations

import re
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any

_DATE_FORMATS = (
    "%d-%m-%Y", "%d/%m/%Y", "%d-%m-%y", "%d/%m/%y",
    "%Y-%m-%d", "%d-%b-%Y", "%d %b %Y", "%d %B %Y",
)


def _decimal(value: Any) -> Decimal | None:
    if value in (None, ""):
        return None
    try:
        return Decimal(str(value).replace(",", "").strip()).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError):
        return None


def normalize_date(value: Any) -> tuple[str | None, str | None]:
    """Return ISO date and an issue; ambiguous numeric dates are not guessed."""
    if value in (None, ""):
        return None, "missing_date"
    raw = str(value).strip()
    from datetime import datetime
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(raw, fmt).date().isoformat(), None
        except ValueError:
            pass
    if re.fullmatch(r"\d{1,2}[/-]\d{1,2}[/-]\d{4}", raw):
        return None, "ambiguous_or_invalid_numeric_date"
    return None, "unrecognized_date_format"


def _field_confidence(value: Any, present: bool) -> str:
    if not present or value in (None, ""):
        return "LOW"
    return "REVIEW_REQUIRED"


def calibrate_and_validate(text: str, fields: dict[str, Any]) -> dict[str, Any]:
    """Annotate existing parser candidates; preserve values and raw TXT verbatim."""
    mapping = {
        "supplier": "supplier_name_candidate",
        "supplier_trn": "supplier_trn_candidate",
        "invoice_number": "invoice_number_candidate",
        "invoice_date": "invoice_date_candidate",
        "currency": "currency_candidate",
        "net_amount": "net_amount_candidate",
        "vat_amount": "vat_amount_candidate",
        "total_amount": "total_amount_candidate",
    }
    confidence = {
        key: _field_confidence(fields.get(source), bool(fields.get(source)))
        for key, source in mapping.items()
    }
    issues: list[dict[str, str]] = []
    normalized_date, date_issue = normalize_date(fields.get("invoice_date_candidate"))
    if date_issue:
        issues.append({"field": "invoice_date", "code": date_issue,
                       "message": "Date could not be normalized confidently; verify against the original."})

    currency = fields.get("currency_candidate")
    if currency and str(currency).upper() not in {"AED", "USD", "EUR", "GBP", "SAR", "INR", "PKR", "QAR", "KWD", "BHD", "OMR", "JPY", "CNY"}:
        issues.append({"field": "currency", "code": "unrecognized_currency",
                       "message": "Currency token is not in the configured recognition list."})
    elif not currency:
        issues.append({"field": "currency", "code": "missing_currency",
                       "message": "Currency was not identified; do not infer it solely from location."})

    net = _decimal(fields.get("net_amount_candidate"))
    vat = _decimal(fields.get("vat_amount_candidate"))
    total = _decimal(fields.get("total_amount_candidate"))
    arithmetic = {"status": "NOT_CHECKED", "expected_total": None, "difference": None}
    if net is not None and vat is not None and total is not None:
        expected = (net + vat).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        difference = (total - expected).quantize(Decimal("0.01"))
        arithmetic = {"status": "PASS" if difference == Decimal("0.00") else "MISMATCH",
                      "expected_total": float(expected), "difference": float(difference)}
        if difference != Decimal("0.00"):
            issues.append({"field": "total_amount", "code": "net_vat_total_mismatch",
                           "message": "Net plus VAT does not equal the extracted total; human review required."})
    else:
        issues.append({"field": "amounts", "code": "incomplete_amount_set",
                       "message": "Net, VAT and total must all be present before arithmetic reconciliation."})

    # Candidate labels and evidence references are diagnostic only. No field is
    # overwritten, and no OCR text is rewritten or discarded.
    return {
        "engine": "AP_PARSER_CALIBRATION_V1",
        "source": "SAVED_TXT",
        "raw_text_preserved": True,
        "normalized": {"invoice_date_iso": normalized_date},
        "field_confidence": confidence,
        "validation": {"arithmetic": arithmetic, "issues": issues,
                       "status": "PASS" if not issues else "REVIEW_REQUIRED"},
        "review_required": True,
        "text_evidence_characters": len(text),
    }
