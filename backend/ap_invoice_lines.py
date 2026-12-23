"""Controlled invoice-line recovery and GL allocation for approved AP invoices.

Uses the existing AP_INVOICE_ITEMS, AP_INVOICE_SUMMARY, AP_INVOICE_AUDIT_LOG,
AP_UPLOAD_INTAKE_QUEUE and AP_GL_ACCOUNT_MASTER objects. This module performs
no DDL and does not change the journal-posting engine.
"""
from __future__ import annotations

from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from datetime import date, datetime
from uuid import UUID
import json

from backend.ap_db import get_connection

CENT = Decimal("0.01")


def _json_safe(value):
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(v) for v in value]
    return value


class InvoiceLineError(ValueError):
    pass


def _money(value, label: str) -> Decimal:
    try:
        return Decimal(str(value)).quantize(CENT, rounding=ROUND_HALF_UP)
    except (InvalidOperation, TypeError, ValueError):
        raise InvoiceLineError(f"{label} must be a valid amount.")


def _invoice(conn, invoice_id: str, *, lock: bool = False):
    try:
        invoice_uuid = str(UUID(str(invoice_id)))
    except (ValueError, TypeError, AttributeError):
        raise InvoiceLineError("Invalid invoice reference.")
    suffix = " FOR UPDATE" if lock else ""
    row = conn.execute(
        """SELECT invoice_id,supplier_name,supplier_trn,transaction_date,subtotal,
                  vat_amount,total_amount,approval_status,processing_status,is_posted,
                  is_duplicate,COALESCE(deleted_flag,'N') AS deleted_flag
           FROM public.AP_INVOICE_SUMMARY WHERE invoice_id=%s""" + suffix,
        (invoice_uuid,),
    ).fetchone()
    if not row or row.get("deleted_flag") == "X":
        raise InvoiceLineError("Registered invoice was not found.")
    if str(row.get("approval_status") or "").upper() != "APPROVED":
        raise InvoiceLineError("Only approved invoices can be edited for JV preparation.")
    if row.get("is_posted") or str(row.get("is_posted") or "").upper() in {"TRUE", "T", "1"}:
        raise InvoiceLineError("Posted invoices are locked. Use the approved reversal/correction workflow.")
    if row.get("is_duplicate") or str(row.get("is_duplicate") or "").upper() in {"TRUE", "T", "1"}:
        raise InvoiceLineError("Duplicate invoices cannot be edited for posting.")
    return row


def _linked_intake(conn, invoice_id: str):
    row = conn.execute(
        """SELECT event_details->>'intake_id' AS intake_id
           FROM public.AP_INVOICE_AUDIT_LOG
           WHERE invoice_id=%s AND event_type='INVOICE_APPROVED_AND_SAVED'
             AND COALESCE(event_details->>'intake_id','')<>''
           ORDER BY created_at DESC LIMIT 1""",
        (invoice_id,),
    ).fetchone()
    return row.get("intake_id") if row else None


def get_invoice_line_editor_data(invoice_id: str) -> dict:
    with get_connection() as conn:
        invoice = _invoice(conn, invoice_id)
        lines = conn.execute(
            """SELECT invoice_item_id,item_description,quantity,unit_price,vat_rate,
                      vat_amount,line_total,gl_code,gl_description,gl_approval_status
               FROM public.AP_INVOICE_ITEMS WHERE invoice_id=%s
               ORDER BY created_at,invoice_item_id""",
            (str(invoice["invoice_id"]),),
        ).fetchall()
        accounts = conn.execute(
            """SELECT account_code,account_name,account_type
               FROM public.AP_GL_ACCOUNT_MASTER
               WHERE is_active=TRUE AND approval_status='APPROVED'
                 AND account_type IN ('EXPENSE','ASSET')
               ORDER BY account_code"""
        ).fetchall()
        intake_id = _linked_intake(conn, str(invoice["invoice_id"]))
        extracted_items = []
        if intake_id:
            intake = conn.execute(
                "SELECT extraction_result FROM public.AP_UPLOAD_INTAKE_QUEUE WHERE intake_id=%s",
                (intake_id,),
            ).fetchone()
            extraction = (intake or {}).get("extraction_result") or {}
            if isinstance(extraction, dict):
                extracted_items = extraction.get("items") or []
        return _json_safe({
            "invoice": dict(invoice),
            "items": [dict(x) for x in lines],
            "accounts": [dict(x) for x in accounts],
            "recovery_available": not bool(lines) and bool(extracted_items),
            "recovery_item_count": len(extracted_items) if isinstance(extracted_items, list) else 0,
            "linked_intake": bool(intake_id),
        })


def recover_invoice_lines(invoice_id: str, actor: str) -> dict:
    """Recover original OCR line records for an approved invoice; never invent lines."""
    with get_connection() as conn:
        invoice = _invoice(conn, invoice_id, lock=True)
        invoice_id = str(invoice["invoice_id"])
        existing = conn.execute(
            "SELECT COUNT(*) AS n FROM public.AP_INVOICE_ITEMS WHERE invoice_id=%s",
            (invoice_id,),
        ).fetchone()
        if int(existing["n"] or 0):
            raise InvoiceLineError("Invoice line records already exist. Open the line editor to review them; recovery will not duplicate them.")
        intake_id = _linked_intake(conn, invoice_id)
        if not intake_id:
            raise InvoiceLineError("The approved invoice has no linked upload record. Use the original invoice PDF to enter its actual line items manually.")
        intake = conn.execute(
            "SELECT extraction_result FROM public.AP_UPLOAD_INTAKE_QUEUE WHERE intake_id=%s",
            (intake_id,),
        ).fetchone()
        extraction = (intake or {}).get("extraction_result") or {}
        extracted = extraction.get("items", []) if isinstance(extraction, dict) else []
        if not isinstance(extracted, list) or not extracted:
            raise InvoiceLineError("No OCR line items were retained for this upload. Use the original invoice PDF to enter the actual lines manually.")
        inserted = 0
        for index, item in enumerate(extracted, 1):
            if not isinstance(item, dict):
                continue
            description = str(item.get("description") or item.get("item_description") or "").strip()
            if not description:
                continue
            quantity = item.get("quantity") or None
            unit_price = item.get("unit_price_excl_vat")
            if unit_price in (None, ""):
                unit_price = item.get("unit_price")
            line_total = item.get("line_total_incl_vat")
            if line_total in (None, ""):
                line_total = item.get("line_total")
            vat_amount = item.get("vat_amount")
            if line_total in (None, "") and item.get("line_net_amount") not in (None, "") and vat_amount not in (None, ""):
                try:
                    line_total = str(Decimal(str(item.get("line_net_amount"))) + Decimal(str(vat_amount)))
                except (InvalidOperation, TypeError, ValueError):
                    line_total = None
            vat_rate = item.get("vat_rate_percent")
            if vat_rate in (None, ""):
                vat_rate = item.get("vat_rate")
            # Retain only values evidenced by extraction; missing values remain
            # visibly incomplete and must be reviewed before allocation/posting.
            conn.execute(
                """INSERT INTO public.AP_INVOICE_ITEMS
                   (invoice_id,supplier_name,supplier_trn,transaction_date,item_description,
                    quantity,unit_price,vat_rate,vat_amount,line_total,
                    classification_status,business_purpose_status,gl_approval_status)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'PENDING','PENDING_REVIEW','NOT_PROPOSED')""",
                (invoice_id, invoice.get("supplier_name"), invoice.get("supplier_trn"),
                 invoice.get("transaction_date"), description, quantity, unit_price,
                 vat_rate, vat_amount, line_total),
            )
            inserted += 1
        if not inserted:
            raise InvoiceLineError("The linked OCR record contains no usable line descriptions. Enter the invoice lines from the original PDF.")
        details = {"invoice_id": invoice_id, "intake_id": str(intake_id), "recovered_line_count": inserted,
                   "source": "saved OCR extraction", "gl_allocation": "not yet assigned"}
        conn.execute(
            """INSERT INTO public.AP_INVOICE_AUDIT_LOG
               (invoice_id,event_type,event_status,event_details)
               VALUES (%s,'INVOICE_LINES_RECOVERED','SUCCESS',%s::jsonb)""",
            (invoice_id, json.dumps(details)),
        )
        conn.execute(
            """INSERT INTO public.AP_SYSTEM_AUDIT_LOG(event_type,event_status,actor,event_details)
               VALUES('AP_INVOICE_LINES_RECOVERED','SUCCESS',%s,%s::jsonb)""",
            (actor, json.dumps(details)),
        )
        return {"recovered": inserted, "message": f"Recovered {inserted} original OCR line item(s). GL allocation is still required."}


def save_invoice_lines(invoice_id: str, items: list, actor: str) -> dict:
    if not isinstance(items, list) or not items or len(items) > 200:
        raise InvoiceLineError("Enter between 1 and 200 invoice lines.")
    prepared = []
    for index, item in enumerate(items, 1):
        if not isinstance(item, dict):
            raise InvoiceLineError(f"Line {index} is invalid.")
        description = str(item.get("description") or "").strip()
        if not description:
            raise InvoiceLineError(f"Line {index}: description is required.")
        try:
            quantity_raw = item.get("quantity")
            quantity = Decimal(str(quantity_raw)) if quantity_raw not in (None, "") else None
            if quantity is not None and quantity <= 0:
                raise InvoiceLineError(f"Line {index}: quantity must be greater than zero.")
            unit_price_raw = item.get("unit_price")
            unit_price = _money(unit_price_raw, f"Line {index} unit price") if unit_price_raw not in (None, "") else None
            vat_rate = Decimal(str(item.get("vat_rate")))
            if vat_rate < 0:
                raise InvoiceLineError(f"Line {index}: VAT rate cannot be negative.")
            vat_amount = _money(item.get("vat_amount"), f"Line {index} VAT")
            line_total = _money(item.get("line_total"), f"Line {index} total")
        except (InvalidOperation, TypeError, ValueError) as exc:
            if isinstance(exc, InvoiceLineError):
                raise
            raise InvoiceLineError(f"Line {index}: enter valid quantity, VAT rate, VAT amount and line total.")
        if vat_amount < 0 or line_total < vat_amount:
            raise InvoiceLineError(f"Line {index}: VAT and total values are inconsistent.")
        gl_code = str(item.get("gl_code") or "").strip()
        if not gl_code:
            raise InvoiceLineError(f"Line {index}: select an approved Expense or Asset GL account.")
        prepared.append({
            "invoice_item_id": str(item.get("invoice_item_id") or "").strip() or None,
            "description": description, "quantity": quantity, "unit_price": unit_price,
            "vat_rate": vat_rate, "vat_amount": vat_amount, "line_total": line_total,
            "gl_code": gl_code,
        })

    with get_connection() as conn:
        invoice = _invoice(conn, invoice_id, lock=True)
        invoice_id = str(invoice["invoice_id"])
        accounts = conn.execute(
            """SELECT account_code,account_name,account_type
               FROM public.AP_GL_ACCOUNT_MASTER
               WHERE is_active=TRUE AND approval_status='APPROVED'
                 AND account_type IN ('EXPENSE','ASSET')"""
        ).fetchall()
        account_map = {str(x["account_code"]): dict(x) for x in accounts}
        line_net_sum = Decimal("0.00")
        line_vat_sum = Decimal("0.00")
        for index, line in enumerate(prepared, 1):
            account = account_map.get(line["gl_code"])
            if not account:
                raise InvoiceLineError(f"Line {index}: GL account {line['gl_code']} is not active, approved and classified as EXPENSE or ASSET.")
            line["gl_description"] = account["account_name"]
            line_net_sum += (line["line_total"] - line["vat_amount"])
            line_vat_sum += line["vat_amount"]
        header_net = _money(invoice.get("subtotal"), "Invoice net amount")
        header_vat = _money(invoice.get("vat_amount"), "Invoice VAT")
        header_total = _money(invoice.get("total_amount"), "Invoice total")
        if abs(line_net_sum - header_net) > CENT or abs(line_vat_sum - header_vat) > CENT or abs(line_net_sum + line_vat_sum - header_total) > CENT:
            raise InvoiceLineError(
                "Line totals do not reconcile to the invoice header. Required: "
                f"Net {header_net:.2f}, VAT {header_vat:.2f}, Total {header_total:.2f}. "
                f"Entered lines: Net {line_net_sum:.2f}, VAT {line_vat_sum:.2f}, Total {(line_net_sum+line_vat_sum):.2f}."
            )
        updated = 0
        inserted = 0
        for line in prepared:
            if line["invoice_item_id"]:
                try:
                    item_uuid = str(UUID(line["invoice_item_id"]))
                except ValueError:
                    raise InvoiceLineError("An invoice line reference is invalid.")
                result = conn.execute(
                    """UPDATE public.AP_INVOICE_ITEMS
                       SET item_description=%s,quantity=%s,unit_price=%s,vat_rate=%s,
                           vat_amount=%s,line_total=%s,gl_code=%s,gl_description=%s,
                           gl_approval_status='APPROVED'
                       WHERE invoice_item_id=%s AND invoice_id=%s
                       RETURNING invoice_item_id""",
                    (line["description"], line["quantity"], line["unit_price"], line["vat_rate"],
                     line["vat_amount"], line["line_total"], line["gl_code"], line["gl_description"],
                     item_uuid, invoice_id),
                ).fetchone()
                if not result:
                    raise InvoiceLineError("A selected line does not belong to this invoice. Refresh and try again.")
                updated += 1
            else:
                conn.execute(
                    """INSERT INTO public.AP_INVOICE_ITEMS
                       (invoice_id,supplier_name,supplier_trn,transaction_date,item_description,
                        quantity,unit_price,vat_rate,vat_amount,line_total,
                        classification_status,business_purpose_status,gl_code,gl_description,gl_approval_status)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'PENDING','PENDING_REVIEW',%s,%s,'APPROVED')""",
                    (invoice_id, invoice.get("supplier_name"), invoice.get("supplier_trn"),
                     invoice.get("transaction_date"), line["description"], line["quantity"],
                     line["unit_price"], line["vat_rate"], line["vat_amount"], line["line_total"],
                     line["gl_code"], line["gl_description"]),
                )
                inserted += 1
        details = {"invoice_id": invoice_id, "updated_line_count": updated,
                   "inserted_line_count": inserted, "net": str(line_net_sum),
                   "vat": str(line_vat_sum), "total": str(line_net_sum + line_vat_sum),
                   "gl_allocations_approved": True}
        conn.execute(
            """INSERT INTO public.AP_INVOICE_AUDIT_LOG
               (invoice_id,event_type,event_status,event_details)
               VALUES (%s,'INVOICE_LINES_AND_GL_ALLOCATED','SUCCESS',%s::jsonb)""",
            (invoice_id, json.dumps(details)),
        )
        conn.execute(
            """INSERT INTO public.AP_SYSTEM_AUDIT_LOG(event_type,event_status,actor,event_details)
               VALUES('AP_INVOICE_LINES_AND_GL_ALLOCATED','SUCCESS',%s,%s::jsonb)""",
            (actor, json.dumps(details)),
        )
        return {"updated": updated, "inserted": inserted, "net": str(line_net_sum),
                "vat": str(line_vat_sum), "total": str(line_net_sum + line_vat_sum),
                "message": "Invoice lines saved and approved GL allocations recorded. Recheck POST TO JV readiness."}
