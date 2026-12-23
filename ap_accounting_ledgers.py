from __future__ import annotations

from datetime import date
from typing import Any


def _date_range(args):
    raw_from = (args.get("date_from") or "").strip()
    raw_to = (args.get("date_to") or "").strip()
    try:
        date_from = date.fromisoformat(raw_from) if raw_from else None
        date_to = date.fromisoformat(raw_to) if raw_to else None
    except ValueError as exc:
        raise ValueError("Invalid date range. Use YYYY-MM-DD.") from exc
    if date_from and date_to and date_from > date_to:
        raise ValueError("Date From cannot be later than Date To.")
    return date_from, date_to


def _rows(sql: str, params: tuple = ()) -> list[dict[str, Any]]:
    from backend.ap_db import get_connection
    with get_connection() as conn:
        result = conn.execute(sql, params).fetchall()
    return [dict(row) for row in result]


def _je_reference_join():
    """Use the independent JE reference only when its optional migration exists."""
    from backend.ap_db import get_connection
    with get_connection() as conn:
        exists = conn.execute("SELECT to_regclass('public.ap_journal_entry_references') IS NOT NULL AS present").fetchone()
    return (", r.je_number", " LEFT JOIN public.AP_JOURNAL_ENTRY_REFERENCES r ON r.journal_id=h.journal_id") if exists and exists["present"] else (", NULL::text AS je_number", "")


def vendor_ledger(args):
    date_from, date_to = _date_range(args)
    vendor = (args.get("vendor") or "").strip()
    je_select, je_join = _je_reference_join()
    sql = """SELECT h.supplier_name AS vendor_name,
                     h.source_invoice_number AS invoice_number,
                     h.journal_number AS journal_number__JE_SELECT__,
                     h.posting_date,
                     h.currency,
                     h.total_debit AS invoice_amount,
                     SUM(h.total_debit) OVER (
                         PARTITION BY h.supplier_name
                         ORDER BY h.posting_date,h.journal_number
                         ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
                     ) AS cumulative_purchases
              FROM public.AP_JOURNAL_HEADERS h__JE_JOIN__
              WHERE h.journal_status='POSTED'
                AND (%s IS NULL OR h.posting_date >= %s)
                AND (%s IS NULL OR h.posting_date <= %s)
                AND (%s = '' OR LOWER(COALESCE(h.supplier_name,'')) = LOWER(%s))
              ORDER BY h.supplier_name, h.posting_date, h.journal_number"""
    sql = sql.replace("__JE_SELECT__", je_select).replace("__JE_JOIN__", je_join)
    return _rows(sql, (date_from,date_from,date_to,date_to,vendor,vendor))


def expense_ledger(args):
    date_from, date_to = _date_range(args)
    category = (args.get("category") or "").strip()
    je_select, je_join = _je_reference_join()
    sql = """SELECT h.supplier_name AS vendor_name,
                     h.source_invoice_number AS invoice_number,
                     h.journal_number__JE_SELECT__,
                     h.posting_date,
                     l.journal_line_id,
                     l.account_code,
                     l.account_name_snapshot AS account_name,
                     COALESCE(ec.category_name, NULLIF(l.account_name_snapshot,''), 'Unclassified') AS expense_category,
                     l.line_description,
                     l.debit,
                     l.credit,
                     l.debit-l.credit AS net_amount,
                     SUM(l.debit-l.credit) OVER (
                         PARTITION BY COALESCE(ec.category_name, NULLIF(l.account_name_snapshot,''), 'Unclassified'),l.account_code
                         ORDER BY h.posting_date,h.journal_number,l.line_number
                         ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
                     ) AS running_balance
              FROM public.AP_JOURNAL_HEADERS h__JE_JOIN__
              JOIN public.AP_JOURNAL_LINES l ON l.journal_id=h.journal_id
              LEFT JOIN public.AP_INVOICE_ITEMS i ON i.invoice_item_id=l.source_invoice_item_id
              LEFT JOIN public.AP_EXPENSE_CATEGORY_MASTER ec ON ec.expense_category_id=i.expense_category_id
              JOIN public.AP_GL_ACCOUNT_MASTER a ON a.account_code=l.account_code
              WHERE h.journal_status='POSTED'
                AND (%s IS NULL OR h.posting_date >= %s)
                AND (%s IS NULL OR h.posting_date <= %s)
                AND l.source_invoice_item_id IS NOT NULL
                AND a.account_type='EXPENSE'
                AND (%s = '' OR LOWER(COALESCE(ec.category_name, NULLIF(l.account_name_snapshot,''), 'Unclassified'))=LOWER(%s))
              ORDER BY expense_category,h.posting_date,h.journal_number,l.line_number"""
    sql = sql.replace("__JE_SELECT__", je_select).replace("__JE_JOIN__", je_join)
    return _rows(sql, (date_from,date_from,date_to,date_to,category,category))


def input_vat_ledger(args):
    date_from, date_to = _date_range(args)
    je_select, je_join = _je_reference_join()
    sql = """SELECT h.supplier_name AS vendor_name,
                     h.source_invoice_number AS invoice_number,
                     h.journal_number__JE_SELECT__,
                     h.posting_date,
                     l.journal_line_id,
                     l.account_code,
                     COALESCE(NULLIF(l.account_name_snapshot,''),a.account_name) AS account_name,
                     l.vat_code,
                     l.vat_amount,
                     l.debit,
                     l.credit,
                     SUM(l.debit-l.credit) OVER (
                         PARTITION BY l.account_code
                         ORDER BY h.posting_date,h.journal_number,l.line_number
                         ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
                     ) AS running_balance
              FROM public.AP_JOURNAL_HEADERS h__JE_JOIN__
              JOIN public.AP_JOURNAL_LINES l ON l.journal_id=h.journal_id
              LEFT JOIN public.AP_GL_ACCOUNT_MASTER a ON a.account_code=l.account_code
              WHERE h.journal_status='POSTED'
                AND (%s IS NULL OR h.posting_date >= %s)
                AND (%s IS NULL OR h.posting_date <= %s)
                AND COALESCE(l.vat_amount,0)>0
                AND LOWER(COALESCE(l.account_name_snapshot,a.account_name,'')) LIKE '%input%vat%'
              ORDER BY h.posting_date,h.journal_number,l.line_number"""
    sql = sql.replace("__JE_SELECT__", je_select).replace("__JE_JOIN__", je_join)
    return _rows(sql, (date_from,date_from,date_to,date_to))


def output_vat_ledger(args):
    # This application is Accounts Payable only. It has no sales/AR posting source.
    _date_range(args)
    return []


def general_ledger(args):
    date_from, date_to = _date_range(args)
    account = (args.get("account_code") or "").strip()
    clauses = ["1=1"]
    params = []
    if account:
        clauses.append("account_code=%s"); params.append(account)
    if date_from:
        clauses.append("posting_date >= %s"); params.append(date_from)
    if date_to:
        clauses.append("posting_date <= %s"); params.append(date_to)
    return _rows("SELECT * FROM public.V_AP_GENERAL_LEDGER WHERE " + " AND ".join(clauses) +
                 " ORDER BY posting_date,journal_number,line_number", tuple(params))
