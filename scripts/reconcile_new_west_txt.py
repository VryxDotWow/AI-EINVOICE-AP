from __future__ import annotations

import argparse
import json

from backend.ap_db import get_connection
from backend.ap_document_processor import build_extraction_result
from backend.ap_artifacts import write_csv_artifacts, artifact_paths
from backend.ap_accounting_exports import persist_extracted_accounting
from backend.ap_excel_register import upsert_pending, refresh_views

SUPPLIER_TRN = "100311953200003"
INVOICE_NUMBER = "012307583"


def main() -> int:
    parser = argparse.ArgumentParser(description="Reconcile saved TXT, CSV, PostgreSQL and Excel for New West Zone invoice 012307583.")
    parser.add_argument("--dry-run", action="store_true", help="Parse the saved TXT and report values without writing database or Excel.")
    args = parser.parse_args()
    with get_connection() as conn:
        rows = conn.execute(
            """SELECT intake_id,batch_id,original_filename,uploaded_at
               FROM public.AP_UPLOAD_INTAKE_QUEUE
               WHERE (extracted_text ILIKE %s OR extraction_result::text ILIKE %s)
                 AND (extracted_text ILIKE %s OR extraction_result::text ILIKE %s)
               ORDER BY uploaded_at DESC""",
            (f"%{INVOICE_NUMBER}%", f"%{INVOICE_NUMBER}%", f"%{SUPPLIER_TRN}%", f"%{SUPPLIER_TRN}%")
        ).fetchall()
        if len(rows) != 1:
            raise SystemExit(f"Expected exactly one matching upload; found {len(rows)}. No changes made.")
        row = rows[0]
        intake_id = str(row["intake_id"])
        txt_path = artifact_paths(intake_id)["text"]
        if not txt_path.is_file():
            raise SystemExit(f"Saved TXT is missing: {txt_path}. No changes made.")
        text = txt_path.read_text(encoding="utf-8")
        result = build_extraction_result(text, "SAVED_TXT_RECONCILIATION")
        fields = result.get("fields", {})
        expected = {
            "supplier_trn_candidate": SUPPLIER_TRN,
            "invoice_number_candidate": INVOICE_NUMBER,
            "invoice_date_candidate": "11/11/2026",
            "currency_candidate": "AED",
            "net_amount_candidate": 16.90,
            "vat_amount_candidate": 0.85,
            "total_amount_candidate": 17.75,
        }
        mismatches = {key: (fields.get(key), value) for key, value in expected.items() if fields.get(key) != value}
        if mismatches:
            raise SystemExit(f"TXT evidence mismatch: {mismatches}. No changes made.")
        if args.dry_run:
            print(json.dumps({"intake_id": intake_id, "fields": fields, "items_detected": len(result.get("items", []))}, indent=2, default=str))
            return 0
        write_csv_artifacts(intake_id, result)
        conn.execute(
            """UPDATE public.AP_UPLOAD_INTAKE_QUEUE
               SET extraction_result=%s::jsonb, updated_at=NOW()
               WHERE intake_id=%s""", (json.dumps(result), intake_id)
        )
        persist_extracted_accounting(conn, intake_id, row["batch_id"], row["original_filename"], result)
        upsert_pending(intake_id, row["original_filename"], row["uploaded_at"], fields)
    refresh_views()
    print(f"Reconciled TXT/CSV/PostgreSQL/Excel for invoice {INVOICE_NUMBER} (intake {intake_id}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
