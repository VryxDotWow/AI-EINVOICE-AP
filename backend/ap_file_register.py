from __future__ import annotations
from datetime import date
from io import BytesIO
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter

COLUMNS = ["Month", "Year", "Date Transaction", "Date Uploaded", "Supplier", "Invoice No.", "Uploaded", "Approved", "Approved Date", "Posted", "Posted Date", "Processing Status", "Original Filename", "Document Type", "Record ID", "Original File"]


def _filters(args):
    return {
        "month": (args.get("month") or "").strip(),
        "year": (args.get("year") or "").strip(),
        "transaction_from": (args.get("transaction_from") or "").strip(),
        "transaction_to": (args.get("transaction_to") or "").strip(),
        "uploaded_from": (args.get("uploaded_from") or "").strip(),
        "uploaded_to": (args.get("uploaded_to") or "").strip(),
        "supplier": (args.get("supplier") or "").strip(),
        "invoice": (args.get("invoice") or "").strip(),
        "uploaded": (args.get("uploaded") or "").strip().upper(),
        "approved": (args.get("approved") or "").strip().upper(),
        "posted": (args.get("posted") or "").strip().upper(),
    }


def get_file_register(args=None):
    f = _filters(args or {})
    sql = """
    WITH intake_links AS (
      SELECT DISTINCT ON (a.event_details->>'intake_id')
        a.event_details->>'intake_id' AS intake_id,
        a.invoice_id
      FROM public.AP_INVOICE_AUDIT_LOG a
      WHERE a.event_type='INVOICE_APPROVED_AND_SAVED'
        AND NULLIF(a.event_details->>'intake_id','') IS NOT NULL
      ORDER BY a.event_details->>'intake_id', a.created_at DESC
    ), records AS (
      SELECT q.intake_id::text AS record_id, q.original_filename,
        q.mime_type, q.local_storage_path, q.processing_status,
        COALESCE(s.transaction_date, s.invoice_date, totals.invoice_date,
          CASE
            WHEN q.extraction_result->'fields'->>'transaction_date_candidate' ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$' THEN (q.extraction_result->'fields'->>'transaction_date_candidate')::date
            WHEN q.extraction_result->'fields'->>'transaction_date_candidate' ~ '^[0-9]{1,2}/[0-9]{1,2}/[0-9]{4}$' THEN to_date(q.extraction_result->'fields'->>'transaction_date_candidate','DD/MM/YYYY')
            WHEN q.extraction_result->'fields'->>'transaction_date_candidate' ~ '^[0-9]{1,2}-[0-9]{1,2}-[0-9]{4}$' THEN to_date(q.extraction_result->'fields'->>'transaction_date_candidate','DD-MM-YYYY')
          END,
          CASE
            WHEN q.extraction_result->'fields'->>'invoice_date_candidate' ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$' THEN (q.extraction_result->'fields'->>'invoice_date_candidate')::date
            WHEN q.extraction_result->'fields'->>'invoice_date_candidate' ~ '^[0-9]{1,2}/[0-9]{1,2}/[0-9]{4}$' THEN to_date(q.extraction_result->'fields'->>'invoice_date_candidate','DD/MM/YYYY')
            WHEN q.extraction_result->'fields'->>'invoice_date_candidate' ~ '^[0-9]{1,2}-[0-9]{1,2}-[0-9]{4}$' THEN to_date(q.extraction_result->'fields'->>'invoice_date_candidate','DD-MM-YYYY')
          END) AS transaction_date,
        q.uploaded_at,
        COALESCE(s.supplier_name, q.extraction_result->'fields'->>'supplier_name_candidate','') AS supplier,
        COALESCE(s.invoice_number, q.extraction_result->'fields'->>'invoice_number_candidate','') AS invoice_number,
        TRUE AS uploaded,
        (s.invoice_id IS NOT NULL AND COALESCE(s.approval_status,'') IN ('APPROVED') AND NOT COALESCE(s.is_rejected,FALSE)) AS approved,
        s.approved_at,
        COALESCE(s.is_posted,FALSE) AS posted,
        s.posted_at,
        COALESCE(q.extraction_result->'fields'->>'document_type_candidate','TAX_INVOICE') AS document_type,
        q.intake_id AS intake_id
      FROM public.AP_UPLOAD_INTAKE_QUEUE q
      LEFT JOIN intake_links l ON l.intake_id=q.intake_id::text
      LEFT JOIN public.AP_INVOICE_SUMMARY s ON s.invoice_id=l.invoice_id
      LEFT JOIN public.AP_INVOICE_TOTAL_AMT totals ON totals.intake_id=q.intake_id
      WHERE TRUE
      UNION ALL
      SELECT s.invoice_id::text, s.original_filename, s.mime_type, s.local_storage_path, s.processing_status,
        COALESCE(s.transaction_date, s.invoice_date), s.uploaded_at,
        COALESCE(s.supplier_name,''), COALESCE(s.invoice_number,''), TRUE,
        (COALESCE(s.approval_status,'')='APPROVED' AND NOT COALESCE(s.is_rejected,FALSE)),
        s.approved_at, COALESCE(s.is_posted,FALSE), s.posted_at,
        'TAX_INVOICE', NULL::uuid
      FROM public.AP_INVOICE_SUMMARY s
      WHERE COALESCE(s.deleted_flag,'N') <> 'X'
        AND NOT EXISTS (SELECT 1 FROM intake_links l WHERE l.invoice_id=s.invoice_id)
    )
    SELECT record_id, original_filename, mime_type, local_storage_path, processing_status,
      transaction_date, uploaded_at, supplier, invoice_number, uploaded,
      approved, approved_at, posted, posted_at, document_type, intake_id
    FROM records WHERE 1=1
    """
    params=[]
    if f['month']:
        sql += " AND EXTRACT(MONTH FROM transaction_date)::int = %s"; params.append(int(f['month']))
    if f['year']:
        sql += " AND EXTRACT(YEAR FROM transaction_date)::int = %s"; params.append(int(f['year']))
    for key, col, op in [('transaction_from','transaction_date','>='),('transaction_to','transaction_date','<='),('uploaded_from','uploaded_at','>='),('uploaded_to','uploaded_at','<')]:
        if f[key]:
            sql += f" AND {col} {op} %s"; params.append(date.fromisoformat(f[key]) if key.startswith('transaction') else date.fromisoformat(f[key]) + __import__('datetime').timedelta(days=1) if key=='uploaded_to' else date.fromisoformat(f[key]))
    if f['supplier']:
        sql += " AND supplier ILIKE %s"; params.append('%'+f['supplier']+'%')
    if f['invoice']:
        sql += " AND invoice_number ILIKE %s"; params.append('%'+f['invoice']+'%')
    for key, col in [('uploaded','uploaded'),('approved','approved'),('posted','posted')]:
        if f[key] in ('YES','NO'):
            sql += f" AND {col} = %s"; params.append(f[key]=='YES')
    sql += " ORDER BY uploaded_at DESC, record_id LIMIT 10000"
    from backend.ap_db import get_connection
    with get_connection() as conn:
        rows = conn.execute(sql, tuple(params)).fetchall()
    result=[]
    for raw in rows:
        r=dict(raw)
        tx=r.get('transaction_date'); up=r.get('uploaded_at')
        r['month'] = tx.strftime('%b') if tx else ''
        r['year'] = tx.year if tx else ''
        r['transaction_date'] = tx.isoformat() if tx else ''
        r['uploaded_at'] = up.isoformat() if up else ''
        r['approved_at'] = r['approved_at'].isoformat() if r.get('approved_at') else ''
        r['posted_at'] = r['posted_at'].isoformat() if r.get('posted_at') else ''
        r['uploaded_status'] = 'YES' if r.get('uploaded') else 'NO'
        r['approved_status'] = 'YES' if r.get('approved') else 'NO'
        r['posted_status'] = 'YES' if r.get('posted') else 'NO'
        r['processing_status'] = r.get('processing_status') or ''
        r.pop('local_storage_path', None)
        r.pop('mime_type', None)
        r['original_file_url'] = (f"/api/uploads/{r['intake_id']}/file" if r.get('intake_id') else f"/api/invoices/{r['record_id']}/file")
        result.append(r)
    return result


def build_file_register_workbook(rows):
    wb=Workbook(); ws=wb.active; ws.title='File Register'
    ws.append(COLUMNS)
    for cell in ws[1]:
        cell.font=Font(bold=True,color='FFFFFF'); cell.fill=PatternFill('solid',fgColor='8A6418'); cell.alignment=Alignment(horizontal='center')
    for r in rows:
        ws.append([r.get('month',''),r.get('year',''),r.get('transaction_date',''),r.get('uploaded_at',''),r.get('supplier',''),r.get('invoice_number',''),r.get('uploaded_status',''),r.get('approved_status',''),r.get('approved_at',''),r.get('posted_status',''),r.get('posted_at',''),r.get('processing_status',''),r.get('original_filename',''),r.get('document_type',''),r.get('record_id',''),r.get('original_file_url','')])
    ws.freeze_panes='A2'; ws.auto_filter.ref=ws.dimensions
    widths=[12,9,16,24,32,22,12,12,24,12,24,20,38,20,38,48]
    for i,w in enumerate(widths,1): ws.column_dimensions[get_column_letter(i)].width=w
    stream=BytesIO(); wb.save(stream); stream.seek(0); return stream
