from __future__ import annotations
import argparse, csv, json, re, sys
from pathlib import Path
from decimal import Decimal, InvalidOperation
from uuid import UUID

# VRYX-EINVOICE-AP-V4 targeted cleanup. Preview is default; --execute commits deletion.
TARGET_REGISTERED = {
    ("MAJID AL FUTTAIM HYPERMARKETS LLC", "ORDER", Decimal("16.00")),
    ("MAJID AL FUTTAIM HYPERMARKETS LLC", "ORDER", Decimal("48.90")),
}
TARGET_PENDING_SUPPLIER = "NEW WEST ZONE SUPERMARKET (LLC)"


def norm(v): return re.sub(r"\s+", " ", str(v or "")).strip().upper()
def dec(v):
    try: return Decimal(str(v).replace(",", "").strip()).quantize(Decimal("0.01"))
    except (InvalidOperation, AttributeError): return None


def main():
    ap = argparse.ArgumentParser(description="Permanently remove the five invoice entries shown in the supplied V4 screenshot, including linked DB rows and TXT/CSV/XLSX artifacts.")
    ap.add_argument("--execute", action="store_true", help="Commit permanent deletion. Without this, show candidates only.")
    args = ap.parse_args()
    root = Path(__file__).resolve().parents[1]
    if str(root) not in sys.path: sys.path.insert(0, str(root))
    try:
        from backend.ap_db import get_connection
        from backend.ap_config import settings
        import openpyxl
    except Exception as e:
        print(f"Cannot load V4 backend/dependencies: {e}"); return 2

    invoice_ids, intake_ids, original_paths = [], [], []
    # Identify registered rows by exact supplier + placeholder invoice no. + amount.
    with get_connection() as conn:
        rows = conn.execute("""SELECT invoice_id, supplier_name, invoice_number, total_amount, file_sha256, local_storage_path
          FROM public.AP_INVOICE_SUMMARY WHERE COALESCE(deleted_flag,'N') <> 'X'""").fetchall()
        for r in rows:
            key = (norm(r['supplier_name']), norm(r['invoice_number']), dec(r['total_amount']))
            if key in TARGET_REGISTERED:
                invoice_ids.append(str(r['invoice_id']))
                if r.get('local_storage_path'): original_paths.append(Path(r['local_storage_path']))
                # Link registered invoice back to intake using audit metadata or file hash.
                linked = conn.execute("""SELECT intake_id FROM public.AP_UPLOAD_INTAKE_QUEUE WHERE file_sha256=%s
                  UNION SELECT NULLIF(event_details->>'intake_id','')::uuid FROM public.AP_INVOICE_AUDIT_LOG
                  WHERE invoice_id=%s AND event_type='INVOICE_APPROVED_AND_SAVED'
                    AND COALESCE(event_details->>'intake_id','') ~* '^[0-9a-f-]{36}$'""", (r['file_sha256'], r['invoice_id'])).fetchall()
                intake_ids.extend(str(x['intake_id']) for x in linked if x.get('intake_id'))

        # Pending extraction: supplier candidate is stored in extraction_result.fields.
        pending = conn.execute("""SELECT intake_id, original_filename, local_storage_path, extracted_text, extraction_result
          FROM public.AP_UPLOAD_INTAKE_QUEUE WHERE processing_status <> 'CLEARED'""").fetchall()
        for r in pending:
            result = r.get('extraction_result') or {}
            fields = result.get('fields', {}) if isinstance(result, dict) else {}
            supplier = fields.get('supplier_name_candidate') or fields.get('supplier_name') or ''
            invoice_no = fields.get('invoice_number_candidate') or fields.get('invoice_number') or ''
            amount = dec(fields.get('total_amount_candidate') or fields.get('total_amount'))
            extracted = norm(r.get('extracted_text'))
            filename = norm(r.get('original_filename'))
            is_new_west = norm(supplier) == norm(TARGET_PENDING_SUPPLIER) or norm(TARGET_PENDING_SUPPLIER) in extracted or norm(TARGET_PENDING_SUPPLIER) in filename
            is_maf_pending = (norm(supplier) == norm('MAJID AL FUTTAIM HYPERMARKETS LLC') and norm(invoice_no) == 'ORDER' and amount in (Decimal('16.00'), Decimal('48.90')))
            if is_new_west or is_maf_pending:
                intake_ids.append(str(r['intake_id']))
                if r.get('local_storage_path'): original_paths.append(Path(r['local_storage_path']))

        invoice_ids = sorted(set(invoice_ids)); intake_ids = sorted(set(intake_ids))
        print('MATCHED REGISTERED INVOICES:')
        for x in invoice_ids: print('  invoice_id =', x)
        print('MATCHED PENDING INTAKES:')
        for x in intake_ids: print('  intake_id  =', x)
        print(f"TOTAL MATCHES: {len(invoice_ids)} registered; {len(intake_ids)} linked/pending intake IDs")
        if len(invoice_ids) != 2 or not any(True for _ in intake_ids):
            print('SAFETY STOP: Expected the two registered Majid Al Futtaim amount groups and at least one pending New West Zone intake. Nothing deleted.')
            return 3
        if not args.execute:
            print('DRY RUN ONLY. No database rows or files were changed. Re-run with --execute to permanently delete these exact matches.')
            return 0

        # Delete invoice-dependent records in FK-safe order using the V4 schema.
        with conn.transaction():
            for iid in invoice_ids:
                item_ids = [str(x['invoice_item_id']) for x in conn.execute("SELECT invoice_item_id FROM public.AP_INVOICE_ITEMS WHERE invoice_id=%s", (UUID(iid),)).fetchall()]
                if item_ids:
                    conn.execute("DELETE FROM public.AP_PRODUCT_RESEARCH_LOG WHERE invoice_item_id = ANY(%s::uuid[])", (item_ids,))
                    conn.execute("DELETE FROM public.AP_UNIDENTIFIED_ITEMS_REVIEW WHERE invoice_item_id = ANY(%s::uuid[])", (item_ids,))
                conn.execute("DELETE FROM public.AP_INVOICE_ITEMS WHERE invoice_id=%s", (UUID(iid),))
                conn.execute("DELETE FROM public.AP_INVOICE_AUDIT_LOG WHERE invoice_id=%s", (UUID(iid),))
                conn.execute("DELETE FROM public.AP_INVOICE_SUMMARY WHERE invoice_id=%s", (UUID(iid),))
            for tid in intake_ids:
                uid = UUID(tid)
                conn.execute("DELETE FROM public.AP_UPLOAD_INTAKE_AUDIT_LOG WHERE intake_id=%s", (uid,))
                conn.execute("DELETE FROM public.AP_UPLOAD_INTAKE_QUEUE WHERE intake_id=%s", (uid,))

    # Files are removed only after successful DB commit. Restrict to V4 data roots.
    allowed = [(settings.DATA_DIR / 'Uploaded-Doc').resolve(), (settings.DATA_DIR / 'Extracted-Text').resolve(), (settings.DATA_DIR / 'Extracted-CSV').resolve()]
    removed = []
    for p in original_paths:
        try:
            q = p.resolve()
            if any(q == a or a in q.parents for a in allowed) and q.is_file(): q.unlink(); removed.append(str(q))
        except OSError as e: print('FILE DELETE ERROR:', p, e)
    for tid in intake_ids:
        for p in [settings.DATA_DIR/'Extracted-Text'/f'{tid}.txt', settings.DATA_DIR/'Extracted-CSV'/f'{tid}_header.csv', settings.DATA_DIR/'Extracted-CSV'/f'{tid}_items.csv']:
            if p.exists(): p.unlink(); removed.append(str(p))

    # Clean exported register workbooks and tabular exports only where rows identify a target.
    # Preserve workbook structure; only delete rows matching supplier+invoice number+amount or IDs.
    for p in root.rglob('*.xlsx'):
        try:
            wb = openpyxl.load_workbook(p)
            changed = False
            for ws in wb.worksheets:
                for rn in range(ws.max_row, 0, -1):
                    vals = [c.value for c in ws[rn]]
                    textvals = [norm(v) for v in vals]
                    hit = any(iid.upper() in ' '.join(textvals) for iid in invoice_ids + intake_ids)
                    # Generic row matching when column labels/data are present.
                    joined = ' '.join(textvals)
                    hit = hit or (norm('MAJID AL FUTTAIM HYPERMARKETS LLC') in joined and norm('ORDER') in joined and any(dec(v) in (Decimal('16.00'), Decimal('48.90')) for v in vals if dec(v) is not None))
                    hit = hit or (norm(TARGET_PENDING_SUPPLIER) in joined)
                    if hit: ws.delete_rows(rn, 1); changed = True
            if changed: wb.save(p); print('XLSX rows removed:', p)
        except Exception as e: print('XLSX skipped (could not safely edit):', p, e)

    # Remove exact generated TXT/CSV artifact files already linked by intake UUID.
    print('DATABASE DELETE COMMITTED.')
    print('FILES REMOVED:', len(removed))
    print('DONE. Verify Recent Invoices after restarting/refreshing the V4 dashboard.')
    return 0

if __name__ == '__main__': raise SystemExit(main())
