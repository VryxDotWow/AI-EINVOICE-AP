"""Read-only Trial Balance reporting for VRYX AI E-Invoicing AP.

This module is intentionally standalone. It does not alter the database,
create or update views, post journals, or modify the existing application.
Register ``trial_balance_bp`` with the Flask app in a separately authorized
integration step.

Data source: public.V_ACC_TRIAL_BALANCE_BY_COMPANY (company-filterable view).
Fallback source: public.V_ACC_TRIAL_BALANCE (all-company view) when no company
filter is requested and the company view is not installed.
"""
from __future__ import annotations

import csv
from decimal import Decimal, InvalidOperation
from io import StringIO, BytesIO
from typing import Any

from flask import Blueprint, jsonify, request, send_file

from backend.ap_db import get_connection

trial_balance_bp = Blueprint("trial_balance", __name__)

COMPANY_VIEW = "public.v_acc_trial_balance_by_company"
ALL_COMPANY_VIEW = "public.v_acc_trial_balance"


def _relation_exists(conn, relation: str) -> bool:
    row = conn.execute("SELECT to_regclass(%s) AS relation", (relation,)).fetchone()
    return bool(row and row.get("relation"))


def _columns(conn, relation: str) -> set[str]:
    schema, table = relation.split(".", 1)
    rows = conn.execute(
        """SELECT column_name FROM information_schema.columns
           WHERE table_schema=%s AND table_name=%s""",
        (schema, table),
    ).fetchall()
    return {str(row["column_name"]).lower() for row in rows}


def _decimal(value: Any) -> Decimal:
    if value is None:
        return Decimal("0")
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return Decimal("0")


def _json_value(value: Any) -> Any:
    if isinstance(value, Decimal):
        return str(value)
    if hasattr(value, "isoformat"):
        return value.isoformat()
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


def _report(company_code: str | None = None) -> dict[str, Any]:
    """Return a read-only Trial Balance with debit/credit control totals."""
    with get_connection() as conn:
        if not _relation_exists(conn, COMPANY_VIEW):
            if company_code:
                raise RuntimeError(
                    "Company Trial Balance view is not installed: "
                    "public.V_ACC_TRIAL_BALANCE_BY_COMPANY."
                )
            if not _relation_exists(conn, ALL_COMPANY_VIEW):
                raise RuntimeError(
                    "Trial Balance views are not installed. Expected "
                    "public.V_ACC_TRIAL_BALANCE and/or "
                    "public.V_ACC_TRIAL_BALANCE_BY_COMPANY."
                )
            source = ALL_COMPANY_VIEW
        else:
            source = COMPANY_VIEW

        columns = _columns(conn, source)
        required = {"account_code", "total_debit", "total_credit", "balance"}
        missing = sorted(required - columns)
        if missing:
            raise RuntimeError(
                f"{source} is missing required Trial Balance columns: {', '.join(missing)}."
            )

        params: tuple[Any, ...] = ()
        where = ""
        if company_code:
            if "company_code" not in columns:
                raise RuntimeError(f"{source} does not expose company_code filtering.")
            where = " WHERE company_code::text = %s"
            params = (company_code,)

        order_columns = [c for c in ("company_code", "account_code") if c in columns]
        order_by = ", ".join(order_columns) if order_columns else "account_code"
        # Show only accounts with a non-zero ending balance. This is
        # intentionally based on the calculated balance, not merely on
        # whether debit or credit activity exists during the period.
        balance_filter = "COALESCE(balance, 0) <> 0"
        if where:
            where += f" AND {balance_filter}"
        else:
            where = f" WHERE {balance_filter}"

        rows = conn.execute(
            f"SELECT * FROM {source}{where} ORDER BY {order_by}", params
        ).fetchall()

    items = [{key: _json_value(value) for key, value in dict(row).items()} for row in rows]
    total_debit = sum((_decimal(row.get("total_debit")) for row in rows), Decimal("0"))
    total_credit = sum((_decimal(row.get("total_credit")) for row in rows), Decimal("0"))
    difference = total_debit - total_credit
    return {
        "source": source,
        "scope": "COMPANY" if company_code else "ALL COMPANIES",
        "company_code": company_code,
        "items": items,
        "record_count": len(items),
        "total_debit": str(total_debit),
        "total_credit": str(total_credit),
        "difference": str(difference),
        "balanced": difference == 0,
        "read_only": True,
    }


def get_trial_balance(company_code: str | None = None) -> dict[str, Any]:
    """Public function for other backend modules; performs SELECTs only."""
    normalized = str(company_code).strip() if company_code is not None else None
    return _report(normalized or None)


@trial_balance_bp.get("/api/accounting/trial-balance/report")
def trial_balance_report():
    company_code = (request.args.get("company_code") or "").strip() or None
    try:
        return jsonify(get_trial_balance(company_code))
    except RuntimeError as exc:
        return jsonify({"error": str(exc)}), 503
    except Exception:
        return jsonify({"error": "Could not load Trial Balance. Check the backend log."}), 503


@trial_balance_bp.get("/api/accounting/trial-balance/export.csv")
def trial_balance_export_csv():
    company_code = (request.args.get("company_code") or "").strip() or None
    try:
        report = get_trial_balance(company_code)
        output = StringIO()
        writer = csv.writer(output)
        writer.writerow(["VRYX TRIAL BALANCE", "Company Code", report.get("company_code") or "All"])
        writer.writerow(["Source", report["source"]])
        writer.writerow(["Total Debit", report["total_debit"]])
        writer.writerow(["Total Credit", report["total_credit"]])
        writer.writerow(["Difference", report["difference"]])
        writer.writerow(["Balanced", "YES" if report["balanced"] else "NO"])
        writer.writerow([])
        fields = list(report["items"][0].keys()) if report["items"] else [
            "account_code", "account_name", "account_type", "normal_balance",
            "total_debit", "total_credit", "balance",
        ]
        writer.writerow(fields)
        for item in report["items"]:
            writer.writerow([item.get(field, "") for field in fields])
        payload = BytesIO(output.getvalue().encode("utf-8-sig"))
        filename = f"VRYX-Trial-Balance-{company_code or 'All-Companies'}.csv"
        return send_file(
            payload,
            mimetype="text/csv; charset=utf-8",
            as_attachment=True,
            download_name=filename,
            max_age=0,
        )
    except RuntimeError as exc:
        return jsonify({"error": str(exc)}), 503
    except Exception:
        return jsonify({"error": "Could not export Trial Balance. Check the backend log."}), 503
