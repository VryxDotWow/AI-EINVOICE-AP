from __future__ import annotations
from uuid import UUID
from typing import Any
from backend.db import get_connection


def create_uploaded_invoice(*, filename: str, mime_type: str, size_bytes: int,
                            sha256: str, storage_path: str, supplier_name: str | None = None,
                            supplier_trn: str | None = None, invoice_number: str | None = None,
                            invoice_date: str | None = None, currency: str = "AED",
                            total_amount: str | None = None) -> dict[str, Any]:
    """Register an original upload. Extraction and classification are later agent stages."""
    with get_connection() as conn:
        # Serialize duplicate checks for identical file hashes to avoid simultaneous duplicate races.
        conn.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (sha256,))
        duplicate = conn.execute(
            """SELECT invoice_id FROM public.AP_INVOICE_SUMMARY
               WHERE file_sha256 = %s
                  OR (%s IS NOT NULL AND %s IS NOT NULL AND %s IS NOT NULL
                      AND supplier_trn = %s AND invoice_number = %s AND invoice_date = %s)
               ORDER BY uploaded_at ASC LIMIT 1""",
            (sha256, supplier_trn, invoice_number, invoice_date,
             supplier_trn, invoice_number, invoice_date),
        ).fetchone()
        supplier_id = None
        if supplier_trn:
            supplier = conn.execute(
                """INSERT INTO public.AP_SUPPLIERS (supplier_name, supplier_trn)
                   VALUES (%s, %s)
                   ON CONFLICT (supplier_trn) DO UPDATE SET
                     supplier_name = COALESCE(NULLIF(EXCLUDED.supplier_name, ''), public.AP_SUPPLIERS.supplier_name),
                     updated_at = NOW()
                   RETURNING supplier_id""",
                (supplier_name or "", supplier_trn),
            ).fetchone()
            supplier_id = supplier["supplier_id"]
        elif supplier_name:
            supplier = conn.execute(
                "SELECT supplier_id FROM public.AP_SUPPLIERS WHERE lower(supplier_name)=lower(%s) LIMIT 1",
                (supplier_name,),
            ).fetchone()
            supplier_id = supplier["supplier_id"] if supplier else None
        row = conn.execute(
            """INSERT INTO public.AP_INVOICE_SUMMARY
               (supplier_id, supplier_name, supplier_trn, invoice_number, invoice_date,
                currency, total_amount, original_filename, mime_type, file_size_bytes,
                file_sha256, local_storage_path, processing_status, is_duplicate,
                is_original_record, duplicate_of_invoice_id, duplicate_review_status,
                uploaded_at, created_at, updated_at)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,
                       'PENDING_EXTRACTION',%s,%s,%s,%s,NOW(),NOW(),NOW())
               RETURNING invoice_id, processing_status, is_duplicate, duplicate_of_invoice_id, uploaded_at""",
            (supplier_id, supplier_name, supplier_trn, invoice_number, invoice_date,
             (currency or "AED").upper()[:3], total_amount, filename, mime_type,
             size_bytes, sha256, storage_path, bool(duplicate), not bool(duplicate),
             duplicate["invoice_id"] if duplicate else None,
             "PENDING_REVIEW" if duplicate else "NOT_APPLICABLE"),
        ).fetchone()
        conn.execute(
            """INSERT INTO public.AP_INVOICE_AUDIT_LOG
               (invoice_id, event_type, event_status, event_details, created_at)
               VALUES (%s,'INVOICE_UPLOADED','SUCCESS',%s::jsonb,NOW())""",
            (row["invoice_id"], '{"stage":"intake","original_preserved":true}'),
        )
        return dict(row)


def list_recent_invoices(limit: int = 50) -> list[dict[str, Any]]:
    with get_connection() as conn:
        rows = conn.execute(
            """SELECT invoice_id, supplier_name, supplier_trn, invoice_number, invoice_date,
                      currency, total_amount, processing_status, is_duplicate, uploaded_at
               FROM public.AP_INVOICE_SUMMARY
               ORDER BY uploaded_at DESC LIMIT %s""", (max(1, min(limit, 200)),)
        ).fetchall()
        return [dict(r) for r in rows]


def dashboard_summary() -> dict[str, Any]:
    with get_connection() as conn:
        row = conn.execute(
            """SELECT COUNT(*) FILTER (WHERE NOT is_duplicate AND NOT is_rejected) AS total_invoices,
                      COALESCE(SUM(total_amount) FILTER (WHERE NOT is_duplicate AND NOT is_rejected),0) AS ap_invoice_value,
                      COUNT(*) FILTER (WHERE processing_status IN ('PENDING_REVIEW','EXCEPTION')) AS need_review,
                      COUNT(*) FILTER (WHERE is_duplicate) AS duplicates
               FROM public.AP_INVOICE_SUMMARY"""
        ).fetchone()
        return dict(row)


def search_product_catalog(*, query: str = "", barcode: str = "", limit: int = 30) -> list[dict[str, Any]]:
    with get_connection() as conn:
        rows = conn.execute(
            """SELECT catalog_id, barcode, product_name, brand, item_sku, supplier_sku,
                      supplier_name, product_description, suggested_category, source_url,
                      identification_confidence, classification_confidence, approval_status,
                      last_verified_at
               FROM ap_catalog.AP_PRODUCT_RESEARCH_CATALOG
               WHERE (%s = '' OR product_name ILIKE %s OR brand ILIKE %s
                      OR item_sku ILIKE %s OR supplier_sku ILIKE %s)
                 AND (%s = '' OR barcode = %s)
               ORDER BY CASE WHEN barcode = %s AND %s <> '' THEN 0 ELSE 1 END,
                        approval_status, product_name
               LIMIT %s""",
            (query, f"%{query}%", f"%{query}%", f"%{query}%", f"%{query}%",
             barcode, barcode, barcode, barcode, max(1, min(limit, 100))),
        ).fetchall()
        return [dict(r) for r in rows]


def add_catalog_product(data: dict[str, Any]) -> dict[str, Any]:
    with get_connection() as conn:
        row = conn.execute(
            """INSERT INTO ap_catalog.AP_PRODUCT_RESEARCH_CATALOG
               (barcode, product_name, normalized_product_name, brand, item_sku, supplier_sku,
                supplier_name, manufacturer, product_size, unit_of_measure, product_description,
                alternate_product_names, suggested_category, identification_source, source_url,
                evidence, identification_confidence, classification_confidence, approval_status)
               VALUES (%s,%s,lower(%s),%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s,%s,'PENDING')
               RETURNING catalog_id, product_name, barcode, brand, suggested_category, approval_status""",
            (data.get("barcode"), data["product_name"], data["product_name"], data.get("brand"),
             data.get("item_sku"), data.get("supplier_sku"), data.get("supplier_name"),
             data.get("manufacturer"), data.get("product_size"), data.get("unit_of_measure"),
             data.get("product_description"), data.get("alternate_product_names") or [],
             data.get("suggested_category"), data.get("identification_source"), data.get("source_url"),
             __import__("json").dumps(data.get("evidence") or {}),
             data.get("identification_confidence"), data.get("classification_confidence")),
        ).fetchone()
        return dict(row)
