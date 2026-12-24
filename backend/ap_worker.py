from __future__ import annotations

import json
import logging
import threading
from pathlib import Path

from backend.ap_db import get_connection
from backend.ap_document_processor import build_extraction_result, extract_document_text
from backend.ap_accounting_exports import persist_extracted_accounting
from backend.ap_expense_classification_library import (
    apply_single_rate_vat_summary,
    classify_expense_item,
    extract_simple_retail_receipt_items,
)
from backend.ap_artifacts import (
    artifact_paths,
    write_text_artifact,
    write_csv_artifacts,
)

log = logging.getLogger("vryx_ap.worker")
_stop = threading.Event()
_thread: threading.Thread | None = None


def _claim_text_conversion():
    """Stage 1: convert each original document to TXT; do not parse fields yet."""
    with get_connection() as conn:
        return conn.execute(
            """WITH candidate AS (
                   SELECT intake_id FROM public.AP_UPLOAD_INTAKE_QUEUE
                   WHERE processing_status = 'PENDING_AGENT'
                   ORDER BY batch_uploaded_at NULLS FIRST, uploaded_at, intake_id
                   FOR UPDATE SKIP LOCKED LIMIT 1
               )
               UPDATE public.AP_UPLOAD_INTAKE_QUEUE q
               SET processing_status='PROCESSING', updated_at=NOW(), failure_reason=NULL
               FROM candidate c WHERE q.intake_id=c.intake_id
               RETURNING q.intake_id, q.local_storage_path, q.mime_type"""
        ).fetchone()


def _claim_csv_conversion():
    """Stage 2: parse TXT only after every file in its upload batch reached TXT stage."""
    with get_connection() as conn:
        return conn.execute(
            """WITH candidate AS (
                   SELECT q.intake_id
                   FROM public.AP_UPLOAD_INTAKE_QUEUE q
                   WHERE q.processing_status='TEXT_READY'
                     AND NOT EXISTS (
                         SELECT 1 FROM public.AP_UPLOAD_INTAKE_QUEUE pending
                         WHERE (
                               (q.batch_id IS NULL AND pending.intake_id=q.intake_id)
                               OR (q.batch_id IS NOT NULL AND pending.batch_id=q.batch_id)
                           )
                           AND pending.processing_status IN ('PENDING_AGENT','PROCESSING')
                     )
                   ORDER BY q.batch_uploaded_at NULLS FIRST, q.uploaded_at, q.intake_id
                   FOR UPDATE OF q SKIP LOCKED LIMIT 1
               )
               UPDATE public.AP_UPLOAD_INTAKE_QUEUE q
               SET processing_status='CSV_PROCESSING', updated_at=NOW(), failure_reason=NULL
               FROM candidate c WHERE q.intake_id=c.intake_id
               RETURNING q.intake_id, q.extracted_text, q.extraction_method"""
        ).fetchone()


def process_one_upload() -> bool:
    """Run strict batch pipeline: all originals -> TXT, then TXT -> CSV."""
    text_row = _claim_text_conversion()
    if text_row:
        intake_id = str(text_row["intake_id"])
        try:
            source = Path(text_row["local_storage_path"])
            if not source.is_file():
                raise FileNotFoundError("Preserved source document is missing from storage.")
            text, method = extract_document_text(source, text_row["mime_type"])
            if len(text.strip()) < 8:
                raise ValueError("No readable invoice text was extracted. Manual review or better scan required.")
            # Stage 1 ends here. No invoice fields or CSV are created at this point.
            write_text_artifact(intake_id, text)
            with get_connection() as conn:
                updated = conn.execute(
                    """UPDATE public.AP_UPLOAD_INTAKE_QUEUE
                       SET processing_status='TEXT_READY', extracted_text=%s,
                           extraction_method=%s, extraction_confidence=NULL,
                           extraction_result=NULL, failure_reason=NULL, updated_at=NOW()
                       WHERE intake_id=%s AND processing_status='PROCESSING'
                       RETURNING intake_id""",
                    (text[:100000], method, intake_id),
                ).fetchone()
            if not updated:
                from backend.ap_artifacts import delete_extraction_artifacts
                delete_extraction_artifacts(intake_id)
                log.info("TXT artifact discarded because intake %s was cleared during processing", intake_id)
            else:
                log.info("TXT conversion complete for intake %s", intake_id)
        except Exception as exc:
            log.exception("TXT conversion failed for intake %s", intake_id)
            with get_connection() as conn:
                conn.execute(
                    """UPDATE public.AP_UPLOAD_INTAKE_QUEUE
                       SET processing_status='FAILED', failure_reason=%s, updated_at=NOW()
                       WHERE intake_id=%s AND processing_status='PROCESSING'""",
                    (f"TXT conversion: {type(exc).__name__}: {exc}"[:1000], intake_id),
                )
        return True

    csv_row = _claim_csv_conversion()
    if not csv_row:
        return False

    intake_id = str(csv_row["intake_id"])
    try:
        paths = artifact_paths(intake_id)
        txt_path = paths["text"]
        if not txt_path.is_file():
            raise FileNotFoundError("Stage 1 TXT file is missing; CSV conversion was stopped.")
        # Critical: stage 2 reads the saved TXT file, not the original PDF/image.
        text = txt_path.read_text(encoding="utf-8")
        result = build_extraction_result(text, csv_row["extraction_method"] or "TXT")
        # Some supermarket printouts use a compact description / quantity /
        # amount row layout. The additive library has a TXT-only fallback for
        # those rows; the existing OCR engine and primary parser stay unchanged.
        if not result.get("items"):
            txt_receipt_items = extract_simple_retail_receipt_items(text)
            if txt_receipt_items:
                result["items"] = txt_receipt_items
                result.setdefault("limitations", []).append(
                    "Retail receipt rows were recovered from saved TXT by the additive receipt library."
                )
        vat_allocated = apply_single_rate_vat_summary(text, result.get("items", []))
        if vat_allocated:
            result.setdefault("limitations", []).append(
                "Item VAT was allocated from the single printed VAT summary only after the item gross total, taxable amount, VAT amount and invoice total reconciled."
            )
        # Expense classification is deliberately linked to the saved TXT file:
        # each parsed item originates from this TXT, never from the original PDF.
        with get_connection() as conn:
            for item in result.get("items", []):
                classification = classify_expense_item(conn, item.get("description", ""))
                item.update({
                    "expense_category_id": classification.get("expense_category_id"),
                    "expense_category": classification.get("expense_category"),
                    "category_confidence": classification.get("confidence", 0),
                    "classification_status": classification.get("classification_status", "NEEDS_REVIEW"),
                    "classification_source": classification.get("source"),
                    "matched_rule": classification.get("matched_rule"),
                    "gl_code": classification.get("gl_code"),
                    "gl_description": classification.get("gl_description"),
                    "gl_approval_status": classification.get("gl_approval_status", "NOT_PROPOSED"),
                })
            result["expense_classification_library"] = "AP_EXPENSE_CLASSIFICATION_RULES"
            # Persist the classified TXT rows in SQL immediately at upload time.
            # Approval later transfers these same classifications to AP_INVOICE_ITEMS.
            conn.execute(
                "DELETE FROM public.AP_UPLOAD_INTAKE_ITEMS WHERE intake_id=%s",
                (intake_id,),
            )
            for line_number, item in enumerate(result.get("items", []), 1):
                conn.execute(
                    """INSERT INTO public.AP_UPLOAD_INTAKE_ITEMS
                       (intake_id,line_number,item_description,raw_line,quantity,
                        unit_price_incl_vat,unit_price_excl_vat,line_net_amount,
                        vat_rate_percent,vat_amount,line_total_incl_vat,vat_detail_status,
                        expense_category_id,expense_category,category_confidence,
                        classification_status,classification_source,matched_rule,
                        gl_code,gl_description,gl_approval_status)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                    (intake_id, line_number, item.get("description"), item.get("raw_line"),
                     item.get("quantity"), item.get("unit_price_incl_vat"),
                     item.get("unit_price_excl_vat"), item.get("line_net_amount"),
                     item.get("vat_rate_percent"), item.get("vat_amount"),
                     item.get("line_total_incl_vat"), item.get("vat_detail_status"),
                     item.get("expense_category_id"), item.get("expense_category") or "General Expense",
                     item.get("category_confidence", 0), item.get("classification_status") or "NEEDS_REVIEW",
                     item.get("classification_source") or "TXT_CLASSIFICATION",
                     item.get("matched_rule"), item.get("gl_code"), item.get("gl_description"),
                     item.get("gl_approval_status") or "NOT_PROPOSED"),
                )
                conn.execute(
                    """INSERT INTO public.AP_EXPENSE_CLASSIFICATION_AUDIT
                       (intake_id,item_description,expense_category_id,category_label,confidence,
                        classification_status,classification_source,matched_rule)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""",
                    (intake_id, item.get("description"), item.get("expense_category_id"),
                     item.get("expense_category") or "General Expense",
                     item.get("category_confidence", 0),
                     item.get("classification_status") or "NEEDS_REVIEW",
                     item.get("classification_source") or "TXT_CLASSIFICATION",
                     item.get("matched_rule")),
                )
            write_csv_artifacts(intake_id, result)
            result["artifacts"] = {"text": True, "header_csv": True, "items_csv": True}
            updated = conn.execute(
                """UPDATE public.AP_UPLOAD_INTAKE_QUEUE
                   SET processing_status='PENDING_REVIEW',
                       extraction_result=%s::jsonb,
                       extraction_confidence=%s,
                       failure_reason=NULL, updated_at=NOW()
                   WHERE intake_id=%s AND processing_status='CSV_PROCESSING'
                   RETURNING intake_id,batch_id,original_filename,uploaded_at""",
                (json.dumps(result), result["field_coverage_percent"], intake_id),
            ).fetchone()
            if updated:
                persist_extracted_accounting(conn, intake_id, updated["batch_id"],
                                             updated["original_filename"], result)
        if not updated:
            from backend.ap_artifacts import delete_extraction_artifacts
            delete_extraction_artifacts(intake_id)
            log.info("CSV artifacts discarded because intake %s was cleared during processing", intake_id)
        else:
            try:
                from backend.ap_excel_register import upsert_pending, refresh_views
                upsert_pending(intake_id, updated["original_filename"], updated.get("uploaded_at"), result.get("fields", {}))
                refresh_views()
            except Exception:
                log.exception("Excel register update failed for intake %s", intake_id)
            log.info("CSV conversion complete from TXT for intake %s", intake_id)
    except Exception as exc:
        log.exception("TXT-to-CSV conversion failed for intake %s", intake_id)
        with get_connection() as conn:
            conn.execute(
                """UPDATE public.AP_UPLOAD_INTAKE_QUEUE
                   SET processing_status='FAILED', failure_reason=%s, updated_at=NOW()
                   WHERE intake_id=%s AND processing_status='CSV_PROCESSING'""",
                (f"TXT-to-CSV conversion: {type(exc).__name__}: {exc}"[:1000], intake_id),
            )
    return True


def worker_loop(poll_seconds: float = 3.0) -> None:
    while not _stop.is_set():
        try:
            worked = process_one_upload()
        except Exception:
            log.exception("AP OCR worker database cycle failed")
            worked = False
        if not worked:
            _stop.wait(poll_seconds)


def start_worker() -> None:
    global _thread
    if _thread and _thread.is_alive():
        return
    try:
        from backend.ap_excel_register import sync_from_database
        sync_result = sync_from_database()
        log.info("Excel register reconciled from PostgreSQL: %s", sync_result)
    except Exception:
        log.exception("Excel register startup reconciliation failed; OCR worker will still start")
    _stop.clear()
    _thread = threading.Thread(target=worker_loop, name="vryx-ap-ocr-worker", daemon=True)
    _thread.start()
    log.info("AP document conversion worker started")


def stop_worker() -> None:
    _stop.set()
