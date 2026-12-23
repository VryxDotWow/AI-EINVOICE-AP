from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from io import BytesIO
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter


def _decimal(value: Any) -> Decimal | None:
    if value in (None, ""):
        return None
    try:
        return Decimal(str(value).replace(",", "").strip())
    except (InvalidOperation, ValueError, TypeError):
        return None


def _date(value: Any) -> date | None:
    if not value:
        return None
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    raw = str(value).strip()
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%m/%d/%Y", "%d-%m-%y", "%d/%m/%y", "%d-%b-%Y", "%d %b %Y", "%d-%b-%y"):
        try:
            return datetime.strptime(raw, fmt).date()
        except ValueError:
            continue
    return None


def persist_extracted_accounting(conn, intake_id: str, batch_id: str | None,
                                  original_filename: str, extraction_result: dict) -> None:
    """Persist machine-extracted receipt totals and input VAT, without approving the invoice."""
    fields = extraction_result.get("fields", {}) if isinstance(extraction_result, dict) else {}
    # TXT is the extraction source of truth. Transaction date is populated from
    # the explicit transaction-date candidate, falling back to the parsed invoice date.
    invoice_date = _date(fields.get("invoice_date_candidate"))
    transaction_date = _date(fields.get("transaction_date_candidate")) or invoice_date
    supplier_name = str(fields.get("supplier_name_candidate") or "").strip() or None
    supplier_trn = str(fields.get("supplier_trn_candidate") or "").strip() or None
    invoice_number = str(fields.get("invoice_number_candidate") or "").strip() or None
    currency = str(fields.get("currency_candidate") or "AED").strip().upper()[:3] or "AED"
    net = _decimal(fields.get("net_amount_candidate"))
    vat = _decimal(fields.get("vat_amount_candidate"))
    total = _decimal(fields.get("total_amount_candidate"))
    month = transaction_date.month if transaction_date else None
    year = transaction_date.year if transaction_date else None

    conn.execute("DELETE FROM public.AP_INPUT_VAT WHERE intake_id=%s", (intake_id,))
    conn.execute(
        """INSERT INTO public.AP_INVOICE_TOTAL_AMT
           (intake_id,batch_id,invoice_number,supplier_name,supplier_trn,invoice_date,month,year,
            original_filename,currency,net_amount,vat_amount,total_amount,extraction_status)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'EXTRACTED_PENDING_REVIEW')
           ON CONFLICT (intake_id) DO UPDATE SET
             batch_id=EXCLUDED.batch_id, invoice_number=EXCLUDED.invoice_number,
             supplier_name=EXCLUDED.supplier_name, supplier_trn=EXCLUDED.supplier_trn,
             invoice_date=EXCLUDED.invoice_date, month=EXCLUDED.month, year=EXCLUDED.year,
             original_filename=EXCLUDED.original_filename, currency=EXCLUDED.currency,
             net_amount=EXCLUDED.net_amount, vat_amount=EXCLUDED.vat_amount,
             total_amount=EXCLUDED.total_amount, extraction_status=EXCLUDED.extraction_status,
             updated_at=NOW()""",
        (intake_id, batch_id, invoice_number, supplier_name, supplier_trn, invoice_date,
         month, year, original_filename, currency, net, vat, total),
    )

    # Keep the registered invoice summary synchronized with values parsed from
    # the saved TXT. Match by immutable upload SHA-256, with exact supplier TRN +
    # invoice number as a fallback for legacy rows; fill missing/placeholder fields
    # and preserve reviewed non-empty data.
    conn.execute(
        """UPDATE public.AP_INVOICE_SUMMARY AS s
           SET invoice_date=COALESCE(s.invoice_date,%s::date),
               transaction_date=COALESCE(s.transaction_date,%s::date,%s::date),
               supplier_name=CASE WHEN NULLIF(BTRIM(s.supplier_name),'') IS NULL THEN COALESCE(%s,s.supplier_name) ELSE s.supplier_name END,
               invoice_number=CASE WHEN NULLIF(BTRIM(s.invoice_number),'') IS NULL OR s.invoice_number='Invoice number pending' THEN COALESCE(%s,s.invoice_number) ELSE s.invoice_number END,
               currency=CASE WHEN NULLIF(BTRIM(s.currency),'') IS NULL OR s.currency='GBP' AND %s='AED' THEN %s ELSE s.currency END,
               subtotal=COALESCE(s.subtotal,%s), vat_amount=COALESCE(s.vat_amount,%s),
               total_amount=COALESCE(s.total_amount,%s)
           FROM public.AP_UPLOAD_INTAKE_QUEUE q
           WHERE q.intake_id=%s::uuid
             AND (s.file_sha256=q.file_sha256 OR (s.supplier_trn=%s AND s.invoice_number=%s))
             AND COALESCE(s.deleted_flag,'N')<>'X'""",
        (invoice_date, invoice_date, invoice_date, supplier_name, invoice_number,
         currency, currency, net, vat, total, intake_id, supplier_trn, invoice_number),
    )

    # Prefer receipt line-level VAT breakdown. Group lines by VAT rate so each rate
    # is a separate input-VAT record. Fall back to receipt/header values if no lines exist.
    grouped: dict[Decimal, dict[str, Decimal]] = {}
    items = extraction_result.get("items", []) if isinstance(extraction_result, dict) else []
    for item in items if isinstance(items, list) else []:
        if not isinstance(item, dict):
            continue
        rate = _decimal(item.get("vat_rate_percent"))
        line_net = _decimal(item.get("line_net_amount"))
        line_vat = _decimal(item.get("vat_amount"))
        line_total = _decimal(item.get("line_total_incl_vat"))
        if rate is None and line_vat is None and line_net is None:
            continue
        rate_key = rate if rate is not None else Decimal("0")
        bucket = grouped.setdefault(rate_key, {"taxable": Decimal("0"), "vat": Decimal("0"), "gross": Decimal("0")})
        if line_net is not None:
            bucket["taxable"] += line_net
        if line_vat is not None:
            bucket["vat"] += line_vat
        if line_total is not None:
            bucket["gross"] += line_total

    if not grouped and (net is not None or vat is not None):
        rate = _decimal(fields.get("vat_rate_percent_candidate")) or Decimal("0")
        grouped[rate] = {"taxable": net or Decimal("0"), "vat": vat or Decimal("0"),
                         "gross": total or ((net or Decimal("0")) + (vat or Decimal("0")))}

    for rate, values in grouped.items():
        conn.execute(
            """INSERT INTO public.AP_INPUT_VAT
               (intake_id,batch_id,invoice_number,supplier_name,supplier_trn,invoice_date,month,year,
                original_filename,currency,taxable_amount,vat_rate_percent,vat_amount,total_amount,extraction_status)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'EXTRACTED_PENDING_REVIEW')
               ON CONFLICT (intake_id,vat_rate_percent) DO UPDATE SET
                 batch_id=EXCLUDED.batch_id, invoice_number=EXCLUDED.invoice_number,
                 supplier_name=EXCLUDED.supplier_name, supplier_trn=EXCLUDED.supplier_trn,
                 invoice_date=EXCLUDED.invoice_date, month=EXCLUDED.month, year=EXCLUDED.year,
                 original_filename=EXCLUDED.original_filename, currency=EXCLUDED.currency,
                 taxable_amount=EXCLUDED.taxable_amount, vat_amount=EXCLUDED.vat_amount,
                 total_amount=EXCLUDED.total_amount, extraction_status=EXCLUDED.extraction_status,
                 updated_at=NOW()""",
            (intake_id, batch_id, invoice_number, supplier_name, supplier_trn, invoice_date,
             month, year, original_filename, currency, values["taxable"], rate,
             values["vat"], values["gross"]),
        )


def _style_sheet(ws) -> None:
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="17365D")
        cell.alignment = Alignment(horizontal="center")
    for col in ws.columns:
        values = [len(str(c.value or "")) for c in col]
        ws.column_dimensions[get_column_letter(col[0].column)].width = min(max(max(values, default=10) + 2, 12), 38)


def build_total_amt_workbook(conn, batch_id: str) -> BytesIO:
    rows = conn.execute(
        """SELECT invoice_number,supplier_name,supplier_trn,invoice_date,
                  COALESCE(month,EXTRACT(MONTH FROM invoice_date)::int) AS month,
                  COALESCE(year,EXTRACT(YEAR FROM invoice_date)::int) AS year,
                  invoice_date AS transaction_date,
                  original_filename,currency,net_amount,vat_amount,total_amount
           FROM public.AP_INVOICE_TOTAL_AMT WHERE batch_id=%s
           ORDER BY invoice_date NULLS LAST,invoice_number,original_filename""", (batch_id,)
    ).fetchall()
    if not rows:
        raise LookupError("No invoice total records exist for this batch. Apply the PostgreSQL migration and reprocess the batch.")
    # Aggregate multiple source receipts only when invoice identity matches.
    grouped: dict[tuple, dict] = {}
    for row in rows:
        key = (row["invoice_number"] or f"PENDING:{row['original_filename']}", row["supplier_trn"] or "", row["invoice_date"], row["currency"])
        entry = grouped.setdefault(key, {**dict(row), "filenames": [], "net": Decimal("0"), "vat": Decimal("0"), "total": Decimal("0")})
        entry["filenames"].append(row["original_filename"])
        for src, dest in (("net_amount", "net"), ("vat_amount", "vat"), ("total_amount", "total")):
            if row[src] is not None:
                entry[dest] += Decimal(str(row[src]))
    wb = Workbook(); ws = wb.active; ws.title = "TOTAL_AMT"
    ws.append(["INVOICE_NO","SUPPLIER_NAME","TRN","TRANSACTION_DATE","INVOICE_DATE","MONTH","YEAR","FILENAME","CURRENCY","NET_AMOUNT","VAT_AMOUNT","TOTAL_AMT"])
    for entry in grouped.values():
        ws.append([entry["invoice_number"], entry["supplier_name"], entry["supplier_trn"],
                   entry["transaction_date"], entry["invoice_date"], entry["month"], entry["year"], " | ".join(entry["filenames"]),
                   entry["currency"], float(entry["net"]), float(entry["vat"]), float(entry["total"])])
    _style_sheet(ws)
    out = BytesIO(); wb.save(out); out.seek(0); return out


def build_input_vat_workbook(conn, batch_id: str) -> BytesIO:
    rows = conn.execute(
        """SELECT invoice_number,supplier_name,supplier_trn,invoice_date,
                  COALESCE(month,EXTRACT(MONTH FROM invoice_date)::int) AS month,
                  COALESCE(year,EXTRACT(YEAR FROM invoice_date)::int) AS year,
                  invoice_date AS transaction_date,
                  original_filename,currency,taxable_amount,vat_rate_percent,vat_amount,total_amount
           FROM public.AP_INPUT_VAT WHERE batch_id=%s
           ORDER BY invoice_date NULLS LAST,invoice_number,vat_rate_percent""", (batch_id,)
    ).fetchall()
    if not rows:
        raise LookupError("No input VAT records exist for this batch. Apply the PostgreSQL migration and reprocess the batch.")
    wb = Workbook(); ws = wb.active; ws.title = "INPUT_VAT"
    ws.append(["INVOICE_NO","SUPPLIER_NAME","TRN","TRANSACTION_DATE","INVOICE_DATE","MONTH","YEAR","FILENAME","CURRENCY","TAXABLE_AMOUNT","VAT_RATE_PERCENT","INPUT_VAT_AMOUNT","GROSS_AMOUNT"])
    for row in rows:
        ws.append([row["invoice_number"],row["supplier_name"],row["supplier_trn"],row["transaction_date"],row["invoice_date"],
                   row["month"],row["year"],row["original_filename"],row["currency"],
                   float(row["taxable_amount"] or 0),float(row["vat_rate_percent"] or 0),
                   float(row["vat_amount"] or 0),float(row["total_amount"] or 0)])
    _style_sheet(ws)
    out = BytesIO(); wb.save(out); out.seek(0); return out
