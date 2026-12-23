from __future__ import annotations

from datetime import datetime, date, date
from pathlib import Path
from threading import RLock
from typing import Any

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter

from backend.ap_config import settings

_REGISTER_LOCK = RLock()
WORKBOOK_PATH = Path(__file__).resolve().parents[1] / "AI_AP_Invoice_Register.xlsx"
SHEET_NAME = "Registered Invoices"
COLUMNS = [
    "Intake ID", "Invoice ID", "Invoice Date", "Document Type", "Invoice Number",
    "Original Invoice Reference", "Supplier", "Supplier TRN", "Currency", "Foreign Currency", "Foreign Amount", "Forex Rate", "Rate Date", "Rate Source", "AED Equivalent",
    "Amount Before VAT", "Input VAT", "Total Amount", "Status", "Uploaded At",
    "Approved At", "Approved By", "Posted At", "Posted By", "Original Filename", "TXT File", "Header CSV", "Items CSV", "Duplicate Status",
    "Payment Method", "Payment Category", "Payment Status", "Payment Review Required", "Transaction Date",
]


def _ensure_sheet(wb):
    if SHEET_NAME in wb.sheetnames:
        ws = wb[SHEET_NAME]
        if ws.max_row == 0:
            ws.append(COLUMNS)
        elif [ws.cell(1, i + 1).value for i in range(len(COLUMNS))] != COLUMNS:
            # Do not overwrite user data. A versioned sheet is used if the header differs.
            name = "Registered Invoices V157"
            ws = wb[name] if name in wb.sheetnames else wb.create_sheet(name)
            if ws.max_row == 0:
                ws.append(COLUMNS)
    else:
        ws = wb.create_sheet(SHEET_NAME)
        ws.append(COLUMNS)
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="8A651B")
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    widths = [38,38,15,20,24,28,34,22,12,18,14,18,26,22,24,22,24,38,42,42,42,18,22,20,22,24]
    for i, width in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = width
    return ws


def _workbook():
    WORKBOOK_PATH.parent.mkdir(parents=True, exist_ok=True)
    if WORKBOOK_PATH.exists():
        wb = load_workbook(WORKBOOK_PATH)
    else:
        wb = Workbook()
    ws = _ensure_sheet(wb)
    return wb, ws


def _value(fields: dict, *keys, default=""):
    for key in keys:
        value = fields.get(key)
        if value not in (None, ""):
            return value
    return default


def _excel_date(value):
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    raw = str(value).strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d-%b-%Y", "%d %b %Y"):
        try:
            return datetime.strptime(raw, fmt).date()
        except ValueError:
            continue
    return raw


def _excel_date(value):
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    raw = str(value).strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d-%b-%Y", "%d %b %Y"):
        try:
            return datetime.strptime(raw, fmt).date()
        except ValueError:
            continue
    return raw


def _upsert(values: dict[str, Any]) -> None:
    with _REGISTER_LOCK:
        wb, ws = _workbook()
        intake_id = str(values.get("Intake ID") or "")
        invoice_id = str(values.get("Invoice ID") or "")
        found = None
        for row in range(2, ws.max_row + 1):
            if intake_id and str(ws.cell(row, 1).value or "") == intake_id:
                found = row; break
            if not intake_id and invoice_id and str(ws.cell(row, 2).value or "") == invoice_id:
                found = row; break
        if found is None:
            found = ws.max_row + 1
        for col, name in enumerate(COLUMNS, 1):
            if name in values:
                ws.cell(found, col).value = values[name]
        ws.auto_filter.ref = ws.dimensions
        temp = WORKBOOK_PATH.with_suffix(".tmp.xlsx")
        wb.save(temp)
        temp.replace(WORKBOOK_PATH)


def upsert_pending(intake_id: str, original_filename: str, uploaded_at, fields: dict[str, Any]) -> None:
    f = fields if isinstance(fields, dict) else {}
    ref = _value(f, "additional_reference_number_candidate", "reference_invoice_number_candidate",
                 "reference_inv_no_candidate", "original_invoice_number_candidate")
    dtype = str(_value(f, "document_type_candidate", "document_type", default="TAX_INVOICE")).upper()
    _upsert({
        "Intake ID": str(intake_id), "Invoice ID": "",
        "Invoice Date": _excel_date(_value(f, "invoice_date_candidate", "transaction_date_candidate")),
        "Transaction Date": _excel_date(_value(f, "transaction_date_candidate", "invoice_date_candidate")),
        "Document Type": dtype, "Invoice Number": _value(f, "invoice_number_candidate"),
        "Original Invoice Reference": ref, "Supplier": _value(f, "supplier_name_candidate"),
        "Supplier TRN": _value(f, "supplier_trn_candidate"),
        "Currency": _value(f, "currency_candidate"),
        "Foreign Currency": _value(f, "foreign_currency_candidate"),
        "Foreign Amount": _value(f, "foreign_amount_candidate"),
        "Forex Rate": _value(f, "forex_rate_candidate"),
        "Rate Date": _value(f, "forex_rate_date_candidate"),
        "Rate Source": _value(f, "forex_rate_source_candidate"),
        "AED Equivalent": _value(f, "aed_equivalent_candidate"),
        "Amount Before VAT": _value(f, "net_amount_candidate", "subtotal_candidate"),
        "Input VAT": _value(f, "vat_amount_candidate"),
        "Total Amount": _value(f, "total_amount_candidate"),
        "Status": "UPLOADED / PENDING", "Uploaded At": str(uploaded_at or ""),
        "Original Filename": original_filename,
        "TXT File": f"data/Extracted-Text/{intake_id}.txt",
        "Header CSV": f"data/Extracted-CSV/{intake_id}_header.csv",
        "Items CSV": f"data/Extracted-CSV/{intake_id}_items.csv",
        "Duplicate Status": _value(f, "duplicate_status_candidate", default="NOT CHECKED"),
        "Payment Method": _value(f, "payment_method_text_candidate", default=""),
        "Payment Category": _value(f, "payment_category_candidate", default="UNKNOWN"),
        "Payment Status": _value(f, "payment_status_candidate", default="NOT_VERIFIED"),
        "Payment Review Required": bool(f.get("payment_review_required", False)),
    })


def mark_approved(intake_id: str, invoice_id: str, approved_at, *, posted: bool = False, approved_by: str = "") -> None:
    _upsert({
        "Intake ID": str(intake_id), "Invoice ID": str(invoice_id),
        "Status": "APPROVED / POSTED" if posted else "APPROVED — NOT POSTED",
        "Approved At": str(approved_at or datetime.now().astimezone().isoformat()),
        "Approved By": approved_by,
        "Posted At": str(approved_at) if posted else "",
        "Posted By": approved_by if posted else "",
    })



def mark_posted(intake_id: str, invoice_id: str, posted_at, *, posted_by: str = "", journal_number: str = "") -> None:
    _upsert({
        "Intake ID": str(intake_id), "Invoice ID": str(invoice_id),
        "Status": "APPROVED / POSTED",
        "Posted At": str(posted_at or datetime.now().astimezone().isoformat()),
        "Posted By": posted_by,
    })


def mark_pending_again(intake_id: str) -> None:
    _upsert({"Intake ID": str(intake_id), "Invoice ID": "", "Status": "UPLOADED / PENDING",
             "Approved At": "", "Approved By": "", "Posted At": "", "Posted By": ""})


def remove_invoice(*, intake_id: str | None = None, invoice_id: str | None = None) -> int:
    """Remove only the selected invoice from every operational/derived register sheet.

    Versioned Registered Invoices sheets are included because older workbooks may
    retain user data under a version suffix after a column-layout change.
    """
    if not intake_id and not invoice_id:
        raise ValueError("An intake ID or invoice ID is required for Excel deletion.")
    removed = 0
    with _REGISTER_LOCK:
        if not WORKBOOK_PATH.exists():
            wb = Workbook()
            _ensure_sheet(wb)
            temp = WORKBOOK_PATH.with_suffix(".tmp.xlsx")
            wb.save(temp)
            temp.replace(WORKBOOK_PATH)
        wb = load_workbook(WORKBOOK_PATH)
        fixed_views = {"Summary Per Invoice", "Input VAT", "Duplicate Invoices", "Posted Invoices"}
        register_sheets = {name for name in wb.sheetnames if name == SHEET_NAME or name.startswith("Registered Invoices ")}
        target_sheets = register_sheets | fixed_views
        for sheet_name in target_sheets:
            if sheet_name not in wb.sheetnames:
                continue
            ws = wb[sheet_name]
            id_col = next((i + 1 for i, v in enumerate(ws[1]) if v.value == "Intake ID"), None)
            inv_col = next((i + 1 for i, v in enumerate(ws[1]) if v.value == "Invoice ID"), None)
            if not id_col and not inv_col:
                continue
            for row in range(ws.max_row, 1, -1):
                match_intake = bool(intake_id and id_col and str(ws.cell(row, id_col).value or "") == str(intake_id))
                match_invoice = bool(invoice_id and inv_col and str(ws.cell(row, inv_col).value or "") == str(invoice_id))
                if match_intake or match_invoice:
                    ws.delete_rows(row, 1)
                    removed += 1
        temp = WORKBOOK_PATH.with_suffix(".tmp.xlsx")
        wb.save(temp)
        temp.replace(WORKBOOK_PATH)
    return removed



def clear_operational_register_rows() -> int:
    """Clear stale invoice rows from operational register sheets after a full AP purge.

    Preserves workbook structure, headers, styles, Sheet1, and unrelated sheets.
    Derived invoice views are emptied and rebuilt by refresh_views().
    """
    cleared = 0
    with _REGISTER_LOCK:
        if not WORKBOOK_PATH.exists():
            return 0
        wb = load_workbook(WORKBOOK_PATH)
        register_sheets = {
            name for name in wb.sheetnames
            if name == SHEET_NAME or name.startswith("Registered Invoices ")
        }
        derived_sheets = {
            "Summary Per Invoice", "Input VAT", "Duplicate Invoices", "Posted Invoices"
        }
        for sheet_name in register_sheets:
            ws = wb[sheet_name]
            if ws.max_row > 1:
                row_count = ws.max_row - 1
                ws.delete_rows(2, row_count)
                cleared += row_count
        for sheet_name in derived_sheets:
            if sheet_name in wb.sheetnames:
                ws = wb[sheet_name]
                if ws.max_row:
                    ws.delete_rows(1, ws.max_row)
        temp = WORKBOOK_PATH.with_suffix(".tmp.xlsx")
        wb.save(temp)
        temp.replace(WORKBOOK_PATH)
    return cleared


def refresh_views() -> None:
    """Refresh derived register worksheets without altering the original Sheet1."""
    with _REGISTER_LOCK:
        if not WORKBOOK_PATH.exists():
            return
        wb = load_workbook(WORKBOOK_PATH)
        source_name = SHEET_NAME if SHEET_NAME in wb.sheetnames else next(
            (name for name in wb.sheetnames if name.startswith("Registered Invoices ")), None
        )
        source = wb[source_name] if source_name else None
        if source is None:
            return
        data = list(source.iter_rows(min_row=2, values_only=True))
        vat_index = COLUMNS.index("Input VAT")
        duplicate_index = COLUMNS.index("Duplicate Status")
        status_index = COLUMNS.index("Status")
        views = {
            "Summary Per Invoice": data,
            "Input VAT": [r for r in data if r[vat_index] not in (None, "", 0, "0")],
            "Duplicate Invoices": [r for r in data if str(r[duplicate_index] or "").upper() in ("DUPLICATE", "TRUE", "YES")],
            "Posted Invoices": [r for r in data if r[status_index] == "APPROVED / POSTED"],
        }
        for name, rows in views.items():
            ws = wb[name] if name in wb.sheetnames else wb.create_sheet(name)
            if ws.max_row:
                ws.delete_rows(1, ws.max_row)
            ws.append(COLUMNS)
            for row in rows:
                ws.append(list(row))
            ws.freeze_panes = "A2"; ws.auto_filter.ref = ws.dimensions
            for cell in ws[1]:
                cell.font = Font(bold=True, color="FFFFFF")
                cell.fill = PatternFill("solid", fgColor="8A651B")
        temp = WORKBOOK_PATH.with_suffix(".tmp.xlsx")
        wb.save(temp); temp.replace(WORKBOOK_PATH)


def sync_from_database() -> dict[str, int]:
    """Reconcile the operational Excel register from PostgreSQL at application startup."""
    from backend.ap_db import get_connection
    pending_count = approved_count = 0
    with get_connection() as conn:
        pending = conn.execute(
            """SELECT intake_id,original_filename,uploaded_at,extraction_result
               FROM public.AP_UPLOAD_INTAKE_QUEUE
               WHERE processing_status='PENDING_REVIEW'
               ORDER BY uploaded_at"""
        ).fetchall()
        approved = conn.execute(
            """SELECT s.invoice_id,s.supplier_name,s.supplier_trn,s.invoice_number,s.invoice_date,s.transaction_date,
                      s.currency,s.foreign_currency,s.foreign_amount,s.forex_rate,s.forex_rate_date,s.forex_rate_source,s.aed_equivalent,s.subtotal,s.vat_amount,s.total_amount,s.is_posted,s.is_duplicate,s.approved_at,
                      s.approved_by_label,s.posted_at,s.posted_by,s.uploaded_at,s.original_filename,s.approval_status,
                      a.event_details->>'intake_id' AS intake_id,
                      COALESCE(a.event_details->>'document_type','TAX_INVOICE') AS document_type,
                      COALESCE(a.event_details->>'additional_reference_number','') AS original_reference
               FROM public.AP_INVOICE_SUMMARY s
               LEFT JOIN LATERAL (
                   SELECT event_details FROM public.AP_INVOICE_AUDIT_LOG
                   WHERE invoice_id=s.invoice_id AND event_type='INVOICE_APPROVED_AND_SAVED'
                   ORDER BY created_at DESC LIMIT 1
               ) a ON TRUE
               WHERE COALESCE(s.deleted_flag,'N')<>'X'
               ORDER BY s.uploaded_at"""
        ).fetchall()
        intake_ids = {str(r['intake_id']) for r in approved if r.get('intake_id')}
        intake_rows = {}
        if intake_ids:
            intake_rows = {str(r['intake_id']): r for r in conn.execute(
                """SELECT intake_id,original_filename,uploaded_at,extraction_result
                   FROM public.AP_UPLOAD_INTAKE_QUEUE WHERE intake_id::text = ANY(%s)""",
                (list(intake_ids),)
            ).fetchall()}
    for row in pending:
        result = row.get('extraction_result') or {}
        fields = result.get('fields', {}) if isinstance(result, dict) else {}
        upsert_pending(str(row['intake_id']), row['original_filename'], row.get('uploaded_at'), fields)
        pending_count += 1
    for row in approved:
        intake_id = str(row.get('intake_id') or '')
        intake = intake_rows.get(intake_id)
        if intake:
            result = intake.get('extraction_result') or {}
            fields = result.get('fields', {}) if isinstance(result, dict) else {}
            upsert_pending(intake_id, intake['original_filename'], intake.get('uploaded_at'), fields)
        _upsert({
            'Intake ID': intake_id, 'Invoice ID': str(row['invoice_id']),
            'Invoice Date': _excel_date(row.get('invoice_date')), 'Transaction Date': _excel_date(row.get('transaction_date') or row.get('invoice_date')),
            'Document Type': row.get('document_type') or 'TAX_INVOICE',
            'Invoice Number': row.get('invoice_number') or '',
            'Original Invoice Reference': row.get('original_reference') or '',
            'Supplier': row.get('supplier_name') or '', 'Supplier TRN': row.get('supplier_trn') or '',
            'Currency': row.get('currency') or '',
            'Foreign Currency': row.get('foreign_currency') or '',
            'Foreign Amount': str(row.get('foreign_amount') or ''),
            'Forex Rate': str(row.get('forex_rate') or ''),
            'Rate Date': str(row.get('forex_rate_date') or ''),
            'Rate Source': row.get('forex_rate_source') or '',
            'AED Equivalent': str(row.get('aed_equivalent') or ''),
            'Amount Before VAT': str(row.get('subtotal') or 0),
            'Input VAT': str(row.get('vat_amount') or 0),
            'Total Amount': str(row.get('total_amount') or 0),
            'Status': 'APPROVED / POSTED' if row.get('is_posted') else 'APPROVED — NOT POSTED',
            'Uploaded At': str(row.get('uploaded_at') or ''), 'Approved At': str(row.get('approved_at') or ''),
            'Approved By': str(row.get('approved_by_label') or ''), 'Posted At': str(row.get('posted_at') or ''),
            'Posted By': str(row.get('posted_by') or ''), 'Original Filename': row.get('original_filename') or '',
            'TXT File': f'data/Extracted-Text/{intake_id}.txt' if intake_id else '',
            'Header CSV': f'data/Extracted-CSV/{intake_id}_header.csv' if intake_id else '',
            'Items CSV': f'data/Extracted-CSV/{intake_id}_items.csv' if intake_id else '',
            'Duplicate Status': 'DUPLICATE' if row.get('is_duplicate') else 'NO',
        })
        approved_count += 1
    refresh_views()
    return {'pending_rows_synced': pending_count, 'approved_rows_synced': approved_count}
