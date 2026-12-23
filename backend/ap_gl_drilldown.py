"""Read-only GL account drill-down / T-account API.

Uses the same existing public.v_ap_general_ledger view as the AP General
Ledger register. No table writes, schema changes, migrations, or sequences.
"""
from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from flask import Blueprint, current_app, jsonify, request

from backend.ap_db import get_connection

ap_gl_drilldown_bp = Blueprint("ap_gl_drilldown", __name__)


def _clean_value(value):
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, UUID):
        return str(value)
    return value


def _clean_rows(rows):
    return [
        {key: _clean_value(value) for key, value in dict(row).items()}
        for row in rows
    ]


@ap_gl_drilldown_bp.get("/api/accounting/gl-drilldown")
def api_gl_account_drilldown():
    """Return posted GL movements in the response shape used by the frontend."""
    account_code = (request.args.get("account_code") or "").strip()
    raw_from = (request.args.get("date_from") or "").strip()
    raw_to = (request.args.get("date_to") or "").strip()

    if not account_code:
        return jsonify({"error": "account_code is required."}), 400

    try:
        date_from = date.fromisoformat(raw_from) if raw_from else None
        date_to = date.fromisoformat(raw_to) if raw_to else None
    except ValueError:
        return jsonify({"error": "Invalid date filter. Use YYYY-MM-DD."}), 400

    if date_from and date_to and date_from > date_to:
        return jsonify({"error": "date_from cannot be later than date_to."}), 400

    # These column names are taken from the installed v_ap_general_ledger
    # definition. It is the same view queried by api_accounting_general_ledger.
    sql = """
        SELECT
            posting_date,
            journal_number,
            journal_id,
            invoice_id,
            invoice_number,
            supplier_name,
            journal_line_id,
            line_number,
            account_code,
            gl_description,
            line_description,
            debit,
            credit,
            vat_code,
            vat_amount
        FROM public.v_ap_general_ledger
        WHERE account_code::text = %s
    """
    params = [account_code]

    if date_from is not None:
        sql += " AND posting_date >= %s"
        params.append(date_from)
    if date_to is not None:
        sql += " AND posting_date <= %s"
        params.append(date_to)

    sql += " ORDER BY posting_date, journal_number, line_number"

    try:
        with get_connection() as conn:
            rows = conn.execute(sql, tuple(params)).fetchall()

        items = _clean_rows(rows)

        total_debit = sum(
            (Decimal(str(row.get("debit") or 0)) for row in items),
            Decimal("0"),
        )
        total_credit = sum(
            (Decimal(str(row.get("credit") or 0)) for row in items),
            Decimal("0"),
        )

        running_balance = Decimal("0")
        for row in items:
            debit = Decimal(str(row.get("debit") or 0))
            credit = Decimal(str(row.get("credit") or 0))
            running_balance += debit - credit
            row["running_balance"] = str(running_balance)
            row["balance_side"] = (
                "DR" if running_balance > 0
                else "CR" if running_balance < 0
                else "ZERO"
            )
            # Frontend account heading expects account_name.
            row["account_name"] = row.get("gl_description") or ""

        net_balance = total_debit - total_credit
        account_name = (
            items[0].get("gl_description", "") if items else ""
        )

        return jsonify({
            "account_code": account_code,
            "account_name": account_name,
            "items": items,
            "total_debit": str(total_debit),
            "total_credit": str(total_credit),
            "closing_balance": str(abs(net_balance)),
            "closing_side": (
                "DR" if net_balance > 0
                else "CR" if net_balance < 0
                else "ZERO"
            ),
            "transaction_count": len(items),
            "read_only": True,
        })

    except Exception as exc:
        current_app.logger.exception(
            "GL drill-down failed for account_code=%s", account_code
        )
        return jsonify({
            "error": "GL drill-down query failed.",
            "detail": f"{type(exc).__name__}: {exc}",
        }), 503
