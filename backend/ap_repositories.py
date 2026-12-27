from __future__ import annotations
from typing import Any
import re
import json
from backend.ap_db import get_connection


def list_recent_invoices(limit: int = 50) -> list[dict[str, Any]]:
    with get_connection() as conn:
        rows = conn.execute(
            """SELECT s.invoice_id, s.supplier_name, s.supplier_trn, s.invoice_number,
                      COALESCE(s.transaction_date, s.invoice_date, txt_source.invoice_date) AS invoice_date,
                      s.currency, s.foreign_currency, s.foreign_amount, s.forex_rate, s.forex_rate_date, s.forex_rate_source, s.aed_equivalent, s.total_amount,
                      CASE
                        WHEN COALESCE((SELECT a.event_details->>'document_type'
                                       FROM public.AP_INVOICE_AUDIT_LOG a
                                       WHERE a.invoice_id=s.invoice_id AND a.event_type='INVOICE_APPROVED_AND_SAVED'
                                       ORDER BY a.created_at DESC LIMIT 1),'TAX_INVOICE')='TAX_CREDIT_NOTE'
                             AND COALESCE(li.item_count,0)>0 THEN li.return_vat
                        WHEN COALESCE((SELECT a.event_details->>'document_type'
                                       FROM public.AP_INVOICE_AUDIT_LOG a
                                       WHERE a.invoice_id=s.invoice_id AND a.event_type='INVOICE_APPROVED_AND_SAVED'
                                       ORDER BY a.created_at DESC LIMIT 1),'TAX_INVOICE')='TAX_CREDIT_NOTE'
                             AND COALESCE(li.item_count,0)=0
                             AND COALESCE(s.subtotal,0)=0
                             AND COALESCE(s.vat_amount,0)>0
                             AND COALESCE(s.total_amount,0)>=COALESCE(s.vat_amount,0)
                        THEN s.total_amount-s.vat_amount
                        ELSE COALESCE(txt_source.extracted_vat_amount, s.vat_amount, 0)
                      END AS vat_amount,
                      s.processing_status, s.is_duplicate,
                      s.uploaded_at, s.deleted_flag, s.approval_status, s.approved_at, s.approved_by,
                      s.is_posted, s.posting_reference, s.posted_at,
                      COALESCE((SELECT a.event_details->>'document_type'
                                FROM public.AP_INVOICE_AUDIT_LOG a
                                WHERE a.invoice_id=s.invoice_id
                                  AND a.event_type='INVOICE_APPROVED_AND_SAVED'
                                ORDER BY a.created_at DESC LIMIT 1),'TAX_INVOICE') AS document_type,
                      (SELECT a.event_details->>'intake_id'
                       FROM public.AP_INVOICE_AUDIT_LOG a
                       WHERE a.invoice_id=s.invoice_id
                         AND a.event_type='INVOICE_APPROVED_AND_SAVED'
                       ORDER BY a.created_at DESC LIMIT 1) AS intake_id,
                      (SELECT COALESCE(
                                  a.event_details->>'additional_reference_number',
                                  a.event_details->>'reference_invoice_number',
                                  a.event_details->>'reference_inv_no',
                                  a.event_details->>'original_invoice_number')
                       FROM public.AP_INVOICE_AUDIT_LOG a
                       WHERE a.invoice_id=s.invoice_id
                         AND a.event_type='INVOICE_APPROVED_AND_SAVED'
                       ORDER BY a.created_at DESC LIMIT 1) AS additional_reference_number
                       ,CASE WHEN COALESCE((SELECT a.event_details->>'document_type'
                                           FROM public.AP_INVOICE_AUDIT_LOG a
                                           WHERE a.invoice_id=s.invoice_id AND a.event_type='INVOICE_APPROVED_AND_SAVED'
                                           ORDER BY a.created_at DESC LIMIT 1),'TAX_INVOICE')='TAX_CREDIT_NOTE'
                                  AND COALESCE(li.item_count,0)>0 THEN li.return_net
                              WHEN COALESCE((SELECT a.event_details->>'document_type'
                                             FROM public.AP_INVOICE_AUDIT_LOG a
                                             WHERE a.invoice_id=s.invoice_id AND a.event_type='INVOICE_APPROVED_AND_SAVED'
                                             ORDER BY a.created_at DESC LIMIT 1),'TAX_INVOICE')='TAX_CREDIT_NOTE'
                                   AND COALESCE(li.item_count,0)=0
                                   AND COALESCE(s.subtotal,0)=0
                                   AND COALESCE(s.vat_amount,0)>0
                                   AND COALESCE(s.total_amount,0)>=COALESCE(s.vat_amount,0)
                              THEN s.vat_amount
                              ELSE s.subtotal END AS display_subtotal,
                       CASE WHEN COALESCE((SELECT a.event_details->>'document_type'
                                           FROM public.AP_INVOICE_AUDIT_LOG a
                                           WHERE a.invoice_id=s.invoice_id AND a.event_type='INVOICE_APPROVED_AND_SAVED'
                                           ORDER BY a.created_at DESC LIMIT 1),'TAX_INVOICE')='TAX_CREDIT_NOTE'
                                  AND COALESCE(li.item_count,0)>0 THEN li.return_vat
                              WHEN COALESCE((SELECT a.event_details->>'document_type'
                                             FROM public.AP_INVOICE_AUDIT_LOG a
                                             WHERE a.invoice_id=s.invoice_id AND a.event_type='INVOICE_APPROVED_AND_SAVED'
                                             ORDER BY a.created_at DESC LIMIT 1),'TAX_INVOICE')='TAX_CREDIT_NOTE'
                                   AND COALESCE(li.item_count,0)=0
                                   AND COALESCE(s.subtotal,0)=0
                                   AND COALESCE(s.vat_amount,0)>0
                                   AND COALESCE(s.total_amount,0)>=COALESCE(s.vat_amount,0)
                              THEN s.total_amount-s.vat_amount
                              ELSE COALESCE(txt_source.extracted_vat_amount, s.vat_amount, 0)
                              END AS display_vat_amount,
                       CASE WHEN COALESCE((SELECT a.event_details->>'document_type'
                                           FROM public.AP_INVOICE_AUDIT_LOG a
                                           WHERE a.invoice_id=s.invoice_id AND a.event_type='INVOICE_APPROVED_AND_SAVED'
                                           ORDER BY a.created_at DESC LIMIT 1),'TAX_INVOICE')='TAX_CREDIT_NOTE'
                                  AND COALESCE(li.item_count,0)>0 THEN li.return_total ELSE s.total_amount END AS display_total_amount
               FROM public.AP_INVOICE_SUMMARY s
               LEFT JOIN LATERAL (
                   /* Resolve the source intake for BOTH pending and approved
                      invoices. Pending Identity Review rows have no approval
                      audit event yet, so match their immutable upload hash. */
                   SELECT COALESCE(
                       t.invoice_date,
                       CASE
                         WHEN q.extraction_result->'fields'->>'transaction_date_candidate' ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$'
                           THEN (q.extraction_result->'fields'->>'transaction_date_candidate')::date
                         WHEN q.extraction_result->'fields'->>'transaction_date_candidate' ~ '^[0-9]{1,2}/[0-9]{1,2}/[0-9]{4}$'
                           THEN to_date(q.extraction_result->'fields'->>'transaction_date_candidate','DD/MM/YYYY')
                         WHEN q.extraction_result->'fields'->>'transaction_date_candidate' ~ '^[0-9]{1,2}-[0-9]{1,2}-[0-9]{4}$'
                           THEN to_date(q.extraction_result->'fields'->>'transaction_date_candidate','DD-MM-YYYY')
                       END,
                       CASE
                         WHEN q.extraction_result->'fields'->>'invoice_date_candidate' ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$'
                           THEN (q.extraction_result->'fields'->>'invoice_date_candidate')::date
                         WHEN q.extraction_result->'fields'->>'invoice_date_candidate' ~ '^[0-9]{1,2}/[0-9]{1,2}/[0-9]{4}$'
                           THEN to_date(q.extraction_result->'fields'->>'invoice_date_candidate','DD/MM/YYYY')
                         WHEN q.extraction_result->'fields'->>'invoice_date_candidate' ~ '^[0-9]{1,2}-[0-9]{1,2}-[0-9]{4}$'
                           THEN to_date(q.extraction_result->'fields'->>'invoice_date_candidate','DD-MM-YYYY')
                       END
                   ) AS invoice_date,
                   CASE
                     WHEN COALESCE(
                         q.extraction_result->'fields'->>'vat_amount_candidate',
                         q.extraction_result->'fields'->>'vat_amount',
                         q.extraction_result->'fields'->>'input_vat_candidate',
                         q.extraction_result->'fields'->>'input_vat'
                     ) ~ '^-?[0-9]+([.][0-9]+)?$'
                     THEN COALESCE(
                         q.extraction_result->'fields'->>'vat_amount_candidate',
                         q.extraction_result->'fields'->>'vat_amount',
                         q.extraction_result->'fields'->>'input_vat_candidate',
                         q.extraction_result->'fields'->>'input_vat'
                     )::numeric
                     ELSE NULL
                   END AS extracted_vat_amount
                   FROM public.AP_UPLOAD_INTAKE_QUEUE q
                   LEFT JOIN public.AP_INVOICE_TOTAL_AMT t ON t.intake_id=q.intake_id
                   WHERE q.file_sha256=s.file_sha256
                      OR q.intake_id::text=(
                         SELECT a.event_details->>'intake_id'
                         FROM public.AP_INVOICE_AUDIT_LOG a
                         WHERE a.invoice_id=s.invoice_id
                           AND a.event_type='INVOICE_APPROVED_AND_SAVED'
                         ORDER BY a.created_at DESC LIMIT 1
                      )
                      OR (
                         NULLIF(q.extraction_result->'fields'->>'supplier_trn_candidate','')=NULLIF(s.supplier_trn,'')
                         AND NULLIF(q.extraction_result->'fields'->>'invoice_number_candidate','')=NULLIF(s.invoice_number,'')
                      )
                   ORDER BY CASE WHEN q.file_sha256=s.file_sha256 THEN 0
                                 WHEN q.intake_id::text=(SELECT a.event_details->>'intake_id'
                                   FROM public.AP_INVOICE_AUDIT_LOG a
                                   WHERE a.invoice_id=s.invoice_id AND a.event_type='INVOICE_APPROVED_AND_SAVED'
                                   ORDER BY a.created_at DESC LIMIT 1) THEN 1
                                 ELSE 2 END,
                            q.uploaded_at DESC
                   LIMIT 1
               ) txt_source ON TRUE
               LEFT JOIN LATERAL (
                   SELECT COUNT(*) AS item_count,
                          ABS(COALESCE(SUM(COALESCE(i.quantity,0)*COALESCE(i.unit_price,0)),0)) AS return_net,
                          GREATEST(
                              ABS(COALESCE(SUM(COALESCE(i.line_total,0)),0))
                              - ABS(COALESCE(SUM(COALESCE(i.quantity,0)*COALESCE(i.unit_price,0)),0)),
                              0
                          ) AS return_vat,
                          ABS(COALESCE(SUM(COALESCE(i.line_total,0)),0)) AS return_total
                   FROM public.AP_INVOICE_ITEMS i WHERE i.invoice_id=s.invoice_id
               ) li ON TRUE
               WHERE COALESCE(s.deleted_flag,'N') <> 'X'
               ORDER BY s.uploaded_at DESC LIMIT %s""", (max(1, min(limit, 200)),)
        ).fetchall()
        return [dict(r) for r in rows]


def dashboard_summary() -> dict[str, Any]:
    """Live dashboard totals: pending OCR intake from accounting extraction tables,
    approved invoices from the registered AP invoice summary.
    """
    with get_connection() as conn:
        row = conn.execute(
            """WITH pending_intake AS (
                   SELECT q.intake_id,
                          COALESCE(t.net_amount, 0) AS source_net,
                          CASE
                            WHEN COALESCE(q.extraction_result->'fields'->>'document_type_candidate','TAX_INVOICE')<>'TAX_CREDIT_NOTE'
                                 AND t.net_amount IS NOT NULL AND t.total_amount IS NOT NULL
                                 AND t.total_amount >= t.net_amount
                                 AND ABS((t.net_amount + COALESCE(v.vat_amount,t.vat_amount,0)) - t.total_amount) > 0.01
                            THEN t.total_amount - t.net_amount
                            ELSE COALESCE(v.vat_amount, t.vat_amount, 0)
                          END AS source_vat,
                          COALESCE(t.total_amount,
                                   COALESCE(t.net_amount, 0) + COALESCE(v.vat_amount, t.vat_amount, 0),
                                   0) AS source_total,
                          COALESCE(q.extraction_result->'fields'->>'document_type_candidate','TAX_INVOICE')='TAX_CREDIT_NOTE' AS is_credit_note
                   FROM public.AP_UPLOAD_INTAKE_QUEUE q
                   LEFT JOIN public.AP_INVOICE_TOTAL_AMT t ON t.intake_id=q.intake_id
                   LEFT JOIN (
                       SELECT intake_id, SUM(COALESCE(vat_amount,0)) AS vat_amount
                       FROM public.AP_INPUT_VAT GROUP BY intake_id
                   ) v ON v.intake_id=q.intake_id
                   WHERE q.processing_status='PENDING_REVIEW'
               ),
               pending_legacy AS (
                   SELECT invoice_id,
                          COALESCE(subtotal, GREATEST(COALESCE(total_amount,0)-COALESCE(vat_amount,0),0),0) AS net_amount,
                          CASE
                            WHEN subtotal IS NOT NULL AND total_amount IS NOT NULL
                                 AND total_amount >= subtotal
                                 AND ABS((subtotal + COALESCE(vat_amount,0)) - total_amount) > 0.01
                            THEN total_amount - subtotal
                            ELSE COALESCE(vat_amount,0)
                          END AS vat_amount,
                          COALESCE(total_amount, COALESCE(subtotal,0)+COALESCE(vat_amount,0),0) AS total_amount
                   FROM public.AP_INVOICE_SUMMARY
                   WHERE COALESCE(deleted_flag,'N')<>'X'
                     AND NOT COALESCE(is_duplicate,FALSE)
                     AND NOT COALESCE(is_rejected,FALSE)
                     AND COALESCE(is_archived,FALSE)=FALSE
                     AND COALESCE(processing_status,'') NOT IN ('PROCESSED','REJECTED','ARCHIVED')
               ),
               approved AS (
                   SELECT s.invoice_id,
                          CASE
                            WHEN COALESCE(a.event_details->>'document_type','TAX_INVOICE')='TAX_CREDIT_NOTE'
                                 AND COALESCE(li.item_count,0)>0 THEN li.return_net
                            WHEN COALESCE(a.event_details->>'document_type','TAX_INVOICE')='TAX_CREDIT_NOTE'
                                 AND COALESCE(li.item_count,0)=0 AND COALESCE(s.subtotal,0)=0
                                 AND COALESCE(s.vat_amount,0)>0 AND COALESCE(s.total_amount,0)>=COALESCE(s.vat_amount,0)
                            THEN s.vat_amount
                            ELSE COALESCE(s.subtotal, GREATEST(COALESCE(s.total_amount,0)-COALESCE(s.vat_amount,0),0),0)
                          END AS net_amount,
                          CASE
                            WHEN COALESCE(a.event_details->>'document_type','TAX_INVOICE')='TAX_CREDIT_NOTE'
                                 AND COALESCE(li.item_count,0)>0 THEN li.return_vat
                            WHEN COALESCE(a.event_details->>'document_type','TAX_INVOICE')='TAX_CREDIT_NOTE'
                                 AND COALESCE(li.item_count,0)=0 AND COALESCE(s.subtotal,0)=0
                                 AND COALESCE(s.vat_amount,0)>0 AND COALESCE(s.total_amount,0)>=COALESCE(s.vat_amount,0)
                            THEN s.total_amount-s.vat_amount
                            WHEN s.subtotal IS NOT NULL AND s.total_amount IS NOT NULL
                                 AND s.total_amount >= s.subtotal
                                 AND ABS((s.subtotal + COALESCE(s.vat_amount,0)) - s.total_amount) > 0.01
                            THEN s.total_amount - s.subtotal
                            ELSE COALESCE(s.vat_amount,0)
                          END AS vat_amount,
                          CASE
                            WHEN COALESCE(a.event_details->>'document_type','TAX_INVOICE')='TAX_CREDIT_NOTE'
                                 AND COALESCE(li.item_count,0)>0 THEN li.return_total
                            ELSE COALESCE(s.total_amount, COALESCE(s.subtotal,0)+COALESCE(s.vat_amount,0),0)
                          END AS total_amount,
                          COALESCE(a.event_details->>'document_type','TAX_INVOICE')='TAX_CREDIT_NOTE' AS is_credit_note
                   FROM public.AP_INVOICE_SUMMARY s
                   LEFT JOIN LATERAL (
                       SELECT COUNT(*) AS item_count,
                              ABS(COALESCE(SUM(COALESCE(i.quantity,0)*COALESCE(i.unit_price,0)),0)) AS return_net,
                              GREATEST(
                              ABS(COALESCE(SUM(COALESCE(i.line_total,0)),0))
                              - ABS(COALESCE(SUM(COALESCE(i.quantity,0)*COALESCE(i.unit_price,0)),0)),
                              0
                          ) AS return_vat,
                              ABS(COALESCE(SUM(COALESCE(i.line_total,0)),0)) AS return_total
                       FROM public.AP_INVOICE_ITEMS i WHERE i.invoice_id=s.invoice_id
                   ) li ON TRUE
                   LEFT JOIN LATERAL (
                       SELECT event_details FROM public.AP_INVOICE_AUDIT_LOG
                       WHERE invoice_id=s.invoice_id AND event_type='INVOICE_APPROVED_AND_SAVED'
                       ORDER BY created_at DESC LIMIT 1
                   ) a ON TRUE
                   WHERE COALESCE(s.deleted_flag,'N')<>'X'
                     AND NOT COALESCE(s.is_duplicate,FALSE)
                     AND NOT COALESCE(s.is_rejected,FALSE)
                     AND COALESCE(s.is_archived,FALSE)=FALSE
                     AND COALESCE(s.is_verified,FALSE)=TRUE
                     AND s.processing_status='PROCESSED'
               )
               SELECT
                   (SELECT COUNT(*) FROM pending_intake)+(SELECT COUNT(*) FROM pending_legacy) AS pending_count,
                   (SELECT COALESCE(SUM(CASE WHEN is_credit_note THEN 0 ELSE source_net END),0) FROM pending_intake)+(SELECT COALESCE(SUM(net_amount),0) FROM pending_legacy) AS pending_before_vat,
                   (SELECT COALESCE(SUM(CASE WHEN is_credit_note THEN 0 ELSE source_vat END),0) FROM pending_intake)+(SELECT COALESCE(SUM(vat_amount),0) FROM pending_legacy) AS pending_input_vat,
                   (SELECT COALESCE(SUM(CASE WHEN is_credit_note THEN 0 ELSE source_total END),0) FROM pending_intake)+(SELECT COALESCE(SUM(total_amount),0) FROM pending_legacy) AS pending_total,
                   -- Pending OCR candidates are not accepted credit notes.
                   -- Do not reduce AP/Input VAT totals until the credit note has
                   -- been approved and its document_type is recorded in the audit log.
                   0::numeric AS pending_returns_before_vat,
                   0::numeric AS pending_return_vat,
                   0::numeric AS pending_returns_total,
                   (SELECT COUNT(*) FROM approved) AS approved_count,
                   (SELECT COALESCE(SUM(CASE WHEN is_credit_note THEN 0 ELSE net_amount END),0) FROM approved) AS approved_before_vat,
                   (SELECT COALESCE(SUM(CASE WHEN is_credit_note THEN 0 ELSE vat_amount END),0) FROM approved) AS approved_input_vat,
                   (SELECT COALESCE(SUM(CASE WHEN is_credit_note THEN 0 ELSE total_amount END),0) FROM approved) AS approved_total,
                   (SELECT COALESCE(SUM(CASE WHEN is_credit_note THEN net_amount ELSE 0 END),0) FROM approved) AS approved_returns_before_vat,
                   (SELECT COALESCE(SUM(CASE WHEN is_credit_note THEN vat_amount ELSE 0 END),0) FROM approved) AS approved_return_vat,
                   (SELECT COALESCE(SUM(CASE WHEN is_credit_note THEN total_amount ELSE 0 END),0) FROM approved) AS approved_returns_total,
                   (SELECT COUNT(*) FROM public.AP_INVOICE_SUMMARY
                     WHERE COALESCE(deleted_flag,'N')<>'X' AND COALESCE(is_duplicate,FALSE)) AS duplicates,
                   (SELECT COUNT(*) FROM public.AP_UPLOAD_INTAKE_QUEUE
                     WHERE processing_status IN ('PENDING_REVIEW','FAILED')) AS need_review"""
        ).fetchone()
        result = dict(row)
        integer_fields = {'pending_count','approved_count','duplicates','need_review'}
        for key, value in list(result.items()):
            if value is not None and key not in integer_fields:
                result[key] = float(value)
        result['total_invoices'] = int(result.get('pending_count') or 0) + int(result.get('approved_count') or 0)
        result['ap_invoice_value'] = float((result.get('pending_total') or 0)+(result.get('approved_total') or 0))
        result['input_vat'] = float((result.get('pending_input_vat') or 0)+(result.get('approved_input_vat') or 0))
        for key in ('pending_returns_before_vat','pending_return_vat','pending_returns_total',
                    'approved_returns_before_vat','approved_return_vat','approved_returns_total'):
            result[key] = float(result.get(key) or 0)
        result['total_returns_before_vat'] = result['pending_returns_before_vat'] + result['approved_returns_before_vat']
        result['total_return_vat'] = result['pending_return_vat'] + result['approved_return_vat']
        result['total_returns'] = result['pending_returns_total'] + result['approved_returns_total']
        result['net_before_vat'] = float((result.get('pending_before_vat') or 0)+(result.get('approved_before_vat') or 0))-result['total_returns_before_vat']
        result['net_input_vat'] = float((result.get('pending_input_vat') or 0)+(result.get('approved_input_vat') or 0))-result['total_return_vat']
        result['net_total'] = result['net_before_vat'] + result['net_input_vat']
        result['vat_compliant'] = None
        return result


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


def dashboard_financial_charts(period: str = "all", date_from: str | None = None,
                               date_to: str | None = None) -> dict[str, Any]:
    """Return PostgreSQL-backed AP chart totals for the selected date window.

    Approved invoices and credit notes feed the VAT and Purchases-vs-Returns
    charts. The Total Invoice-vs-Return chart additionally includes pending
    review uploads, matching the register-level comparison introduced in
    Sequence 174. Monthly AP Spend is net of approved returns and follows the
    same period/custom-date selection as the other charts.
    """
    allowed = {"month", "quarter", "year", "all", "custom"}
    period = period if period in allowed else "all"
    with get_connection() as conn:
        rows = conn.execute(
            """WITH classified AS (
                   SELECT s.invoice_id, s.invoice_date,
                          CASE WHEN COALESCE(a.event_details->>'document_type','TAX_INVOICE')='TAX_CREDIT_NOTE' AND COALESCE(li.item_count,0)>0 THEN li.return_net
                               WHEN COALESCE(a.event_details->>'document_type','TAX_INVOICE')='TAX_CREDIT_NOTE'
                                    AND COALESCE(li.item_count,0)=0 AND COALESCE(s.subtotal,0)=0
                                    AND COALESCE(s.vat_amount,0)>0 AND COALESCE(s.total_amount,0)>=COALESCE(s.vat_amount,0)
                               THEN COALESCE(s.vat_amount,0)::numeric
                               ELSE COALESCE(s.subtotal,0)::numeric END AS net_amount,
                          CASE WHEN COALESCE(a.event_details->>'document_type','TAX_INVOICE')='TAX_CREDIT_NOTE' AND COALESCE(li.item_count,0)>0 THEN li.return_vat
                               WHEN COALESCE(a.event_details->>'document_type','TAX_INVOICE')='TAX_CREDIT_NOTE'
                                    AND COALESCE(li.item_count,0)=0 AND COALESCE(s.subtotal,0)=0
                                    AND COALESCE(s.vat_amount,0)>0 AND COALESCE(s.total_amount,0)>=COALESCE(s.vat_amount,0)
                               THEN (COALESCE(s.total_amount,0)-COALESCE(s.vat_amount,0))::numeric
                               WHEN s.subtotal IS NOT NULL AND s.total_amount IS NOT NULL
                                    AND s.total_amount >= s.subtotal
                                    AND ABS((s.subtotal + COALESCE(s.vat_amount,0)) - s.total_amount) > 0.01
                               THEN (s.total_amount - s.subtotal)::numeric
                               ELSE COALESCE(s.vat_amount,0)::numeric END AS vat_amount,
                          CASE WHEN COALESCE(a.event_details->>'document_type','TAX_INVOICE')='TAX_CREDIT_NOTE' AND COALESCE(li.item_count,0)>0 THEN li.return_total ELSE COALESCE(s.total_amount,0)::numeric END AS total_amount,
                          COALESCE(a.event_details->>'document_type','TAX_INVOICE') AS document_type
                   FROM public.AP_INVOICE_SUMMARY s
                   LEFT JOIN LATERAL (
                        SELECT COUNT(*) AS item_count,
                               ABS(COALESCE(SUM(COALESCE(i.quantity,0)*COALESCE(i.unit_price,0)),0)) AS return_net,
                               GREATEST(
                                  ABS(COALESCE(SUM(COALESCE(i.line_total,0)),0))
                                  - ABS(COALESCE(SUM(COALESCE(i.quantity,0)*COALESCE(i.unit_price,0)),0)),
                                  0
                               ) AS return_vat,
                               ABS(COALESCE(SUM(COALESCE(i.line_total,0)),0)) AS return_total
                        FROM public.AP_INVOICE_ITEMS i WHERE i.invoice_id=s.invoice_id
                    ) li ON TRUE
                    LEFT JOIN LATERAL (
                       SELECT event_details FROM public.AP_INVOICE_AUDIT_LOG
                       WHERE invoice_id=s.invoice_id
                         AND event_type='INVOICE_APPROVED_AND_SAVED'
                       ORDER BY created_at DESC LIMIT 1
                    ) a ON TRUE
                    WHERE COALESCE(s.deleted_flag,'N')<>'X'
                      AND NOT COALESCE(s.is_duplicate,FALSE)
                      AND NOT COALESCE(s.is_rejected,FALSE)
                      AND COALESCE(s.is_archived,FALSE)=FALSE
                      AND COALESCE(s.is_verified,FALSE)=TRUE
                      AND s.processing_status='PROCESSED'
                      AND (
                        (%s='all') OR
                        (%s='month' AND date_trunc('month',COALESCE(s.invoice_date,s.uploaded_at::date))=date_trunc('month',CURRENT_DATE)) OR
                        (%s='quarter' AND date_trunc('quarter',COALESCE(s.invoice_date,s.uploaded_at::date))=date_trunc('quarter',CURRENT_DATE)) OR
                        (%s='year' AND date_trunc('year',COALESCE(s.invoice_date,s.uploaded_at::date))=date_trunc('year',CURRENT_DATE)) OR
                        (%s='custom' AND (%s::date IS NULL OR COALESCE(s.invoice_date,s.uploaded_at::date)>=%s::date)
                                       AND (%s::date IS NULL OR COALESCE(s.invoice_date,s.uploaded_at::date)<=%s::date))
                      )
               )
               SELECT
                 COALESCE(SUM(vat_amount) FILTER (WHERE document_type<>'TAX_CREDIT_NOTE'),0) AS invoice_vat,
                 COALESCE(ABS(SUM(vat_amount) FILTER (WHERE document_type='TAX_CREDIT_NOTE')),0) AS return_vat,
                 COALESCE(SUM(net_amount) FILTER (WHERE document_type<>'TAX_CREDIT_NOTE'),0) AS purchase_net,
                 COALESCE(ABS(SUM(net_amount) FILTER (WHERE document_type='TAX_CREDIT_NOTE')),0) AS return_net,
                 COALESCE(SUM(total_amount) FILTER (WHERE document_type<>'TAX_CREDIT_NOTE'),0) AS purchase_total,
                 COALESCE(ABS(SUM(total_amount) FILTER (WHERE document_type='TAX_CREDIT_NOTE')),0) AS return_total,
                 COUNT(*) FILTER (WHERE document_type='TAX_CREDIT_NOTE') AS return_count,
                 COUNT(*) FILTER (WHERE document_type<>'TAX_CREDIT_NOTE') AS invoice_count
               FROM classified""",
            (period, period, period, period, period,
             date_from, date_from, date_to, date_to),
        ).fetchone()
        values = dict(rows)
        for key, value in list(values.items()):
            values[key] = float(value or 0) if key not in {"return_count", "invoice_count"} else int(value or 0)
        values["net_vat"] = values["invoice_vat"] - values["return_vat"]
        values["net_ap"] = values["purchase_total"] - values["return_total"]
        values["net_purchase_amount"] = values["purchase_net"] - values["return_net"]

        # Sequence 174: the register-level total chart includes approved rows
        # plus only PENDING_REVIEW queue rows. A completed queue row is never
        # added again, because its approved invoice is already in classified.
        # Pending review records are period-filtered by upload date, matching
        # the existing Sequence 174 register-level chart definition. OCR date
        # candidates remain unnormalized until human approval.
        pending_totals = conn.execute(
            """WITH pending_docs AS (
                   SELECT
                     COALESCE(NULLIF(x.f->>'document_type_candidate',''),'TAX_INVOICE') AS document_type,
                     COALESCE(
                         t.net_amount,
                         CASE
                             WHEN COALESCE(x.f->>'net_amount_candidate','') ~ '^-?[0-9]+([.][0-9]+)?$'
                             THEN (x.f->>'net_amount_candidate')::numeric
                         END,
                         GREATEST(
                             COALESCE(t.total_amount,
                                 CASE
                                     WHEN COALESCE(x.f->>'total_amount_candidate','') ~ '^-?[0-9]+([.][0-9]+)?$'
                                     THEN (x.f->>'total_amount_candidate')::numeric
                                 END, 0
                             ) - COALESCE(v.vat_amount,t.vat_amount,0),
                             0
                         )
                     ) AS net_amount,
                     COALESCE(
                         v.vat_amount,
                         t.vat_amount,
                         CASE
                             WHEN COALESCE(x.f->>'vat_amount_candidate','') ~ '^-?[0-9]+([.][0-9]+)?$'
                             THEN (x.f->>'vat_amount_candidate')::numeric
                         END,
                         0
                     ) AS vat_amount,
                     COALESCE(
                         t.total_amount,
                         CASE
                             WHEN COALESCE(x.f->>'total_amount_candidate','') ~ '^-?[0-9]+([.][0-9]+)?$'
                             THEN (x.f->>'total_amount_candidate')::numeric
                         END,
                         COALESCE(t.net_amount,0) + COALESCE(v.vat_amount,t.vat_amount,0)
                     ) AS total_amount,
                     q.uploaded_at::date AS record_date
                   FROM public.AP_UPLOAD_INTAKE_QUEUE q
                   CROSS JOIN LATERAL (
                       SELECT COALESCE(q.extraction_result->'fields','{}'::jsonb) AS f
                   ) x
                   LEFT JOIN public.AP_INVOICE_TOTAL_AMT t ON t.intake_id=q.intake_id
                   LEFT JOIN (
                       SELECT intake_id, SUM(COALESCE(vat_amount,0)) AS vat_amount
                       FROM public.AP_INPUT_VAT
                       GROUP BY intake_id
                   ) v ON v.intake_id=q.intake_id
                   WHERE q.processing_status='PENDING_REVIEW'
               ), filtered_pending AS (
                   SELECT * FROM pending_docs
                   WHERE (%s='all') OR
                         (%s='month' AND date_trunc('month',record_date)=date_trunc('month',CURRENT_DATE)) OR
                         (%s='quarter' AND date_trunc('quarter',record_date)=date_trunc('quarter',CURRENT_DATE)) OR
                         (%s='year' AND date_trunc('year',record_date)=date_trunc('year',CURRENT_DATE)) OR
                         (%s='custom' AND (%s::date IS NULL OR record_date >= %s::date)
                                        AND (%s::date IS NULL OR record_date <= %s::date))
               )
               SELECT
                 COALESCE(SUM(ABS(net_amount)) FILTER (WHERE document_type<>'TAX_CREDIT_NOTE'),0) AS pending_purchase_net,
                 COALESCE(SUM(ABS(vat_amount)) FILTER (WHERE document_type<>'TAX_CREDIT_NOTE'),0) AS pending_invoice_vat,
                 COALESCE(SUM(ABS(total_amount)) FILTER (WHERE document_type<>'TAX_CREDIT_NOTE'),0) AS pending_purchase_total,
                 COALESCE(SUM(ABS(net_amount)) FILTER (WHERE document_type='TAX_CREDIT_NOTE'),0) AS pending_return_net,
                 COALESCE(SUM(ABS(vat_amount)) FILTER (WHERE document_type='TAX_CREDIT_NOTE'),0) AS pending_return_vat,
                 COALESCE(SUM(ABS(total_amount)) FILTER (WHERE document_type='TAX_CREDIT_NOTE'),0) AS pending_return_total
               FROM filtered_pending""",
            (period, period, period, period, period,
             date_from, date_from, date_to, date_to),
        ).fetchone()

        # Include current pending-review OCR intake alongside approved AP invoices
        # in the VAT and Purchases-vs-Returns charts. This prevents a dashboard
        # containing only pending invoices from incorrectly displaying "No data".
        # Keep the two invoice states separately available to the dashboard.
        # invoice_vat is the approved/processed amount from AP_INVOICE_SUMMARY.
        values["approved_input_vat"] = float(values["invoice_vat"] or 0)
        values["pending_input_vat"] = float(pending_totals["pending_invoice_vat"] or 0)
        values["invoice_vat"] = values["approved_input_vat"] + values["pending_input_vat"]
        values["return_vat"] += float(pending_totals["pending_return_vat"] or 0)
        values["purchase_net"] += float(pending_totals["pending_purchase_net"] or 0)
        values["return_net"] += float(pending_totals["pending_return_net"] or 0)
        values["purchase_total"] += float(pending_totals["pending_purchase_total"] or 0)
        values["return_total"] += float(pending_totals["pending_return_total"] or 0)
        values["all_purchase_total"] = values["purchase_total"] + float(pending_totals["pending_purchase_total"] or 0)
        values["all_return_total"] = values["return_total"] + float(pending_totals["pending_return_total"] or 0)
        values["all_net_ap"] = values["all_purchase_total"] - values["all_return_total"]

        # Approval status is a current-state distribution, not an event count.
        # Undo Approval requeues the same intake as PENDING_REVIEW; DISTINCT ON
        # with priority prevents that invoice also being counted as REVERSED.
        status_rows = conn.execute(
            """WITH status_rows AS (
                   SELECT q.intake_id::text AS record_key, 'PENDING'::text AS status,
                          q.uploaded_at::date AS record_date, 1 AS priority
                   FROM public.AP_UPLOAD_INTAKE_QUEUE q
                   WHERE q.processing_status='PENDING_REVIEW'
                   UNION ALL
                   SELECT COALESCE(NULLIF(a.event_details->>'intake_id',''),s.invoice_id::text) AS record_key,
                          'APPROVED'::text AS status,
                          COALESCE(s.invoice_date,s.uploaded_at::date) AS record_date, 2 AS priority
                   FROM public.AP_INVOICE_SUMMARY s
                   LEFT JOIN LATERAL (
                       SELECT event_details FROM public.AP_INVOICE_AUDIT_LOG
                       WHERE invoice_id=s.invoice_id AND event_type='INVOICE_APPROVED_AND_SAVED'
                       ORDER BY created_at DESC LIMIT 1
                   ) a ON TRUE
                   WHERE s.approval_status='APPROVED'
                     AND COALESCE(s.deleted_flag,'N')<>'X'
                     AND NOT COALESCE(s.is_duplicate,FALSE)
                     AND NOT COALESCE(s.is_rejected,FALSE)
                     AND COALESCE(s.is_archived,FALSE)=FALSE
                   UNION ALL
                   SELECT COALESCE(NULLIF(r.event_details->>'intake_id',''),s.invoice_id::text) AS record_key,
                          'REVERSED'::text AS status,
                          COALESCE(s.invoice_date,s.uploaded_at::date) AS record_date, 3 AS priority
                   FROM public.AP_INVOICE_SUMMARY s
                   LEFT JOIN LATERAL (
                       SELECT event_details FROM public.AP_INVOICE_AUDIT_LOG
                       WHERE invoice_id=s.invoice_id AND event_type='APPROVAL_REVERSED'
                       ORDER BY created_at DESC LIMIT 1
                   ) r ON TRUE
                   WHERE s.approval_status='REVERSED'
                     AND NOT COALESCE(s.is_duplicate,FALSE)
                     AND NOT COALESCE(s.is_rejected,FALSE)
               ), current_status AS (
                   SELECT DISTINCT ON (record_key) record_key,status,record_date
                   FROM status_rows
                   ORDER BY record_key,priority
               ), filtered_status AS (
                   SELECT * FROM current_status
                   WHERE (%s='all') OR
                         (%s='month' AND date_trunc('month',record_date)=date_trunc('month',CURRENT_DATE)) OR
                         (%s='quarter' AND date_trunc('quarter',record_date)=date_trunc('quarter',CURRENT_DATE)) OR
                         (%s='year' AND date_trunc('year',record_date)=date_trunc('year',CURRENT_DATE)) OR
                         (%s='custom' AND (%s::date IS NULL OR record_date >= %s::date)
                                        AND (%s::date IS NULL OR record_date <= %s::date))
               )
               SELECT COUNT(*) FILTER (WHERE status='PENDING') AS pending,
                      COUNT(*) FILTER (WHERE status='APPROVED') AS approved,
                      COUNT(*) FILTER (WHERE status='REVERSED') AS reversed
               FROM filtered_status""",
            (period, period, period, period, period, date_from, date_from, date_to, date_to),
        ).fetchone()
        values["status_counts"] = {key: int(status_rows[key] or 0) for key in ("pending", "approved", "reversed")}

        # Build the monthly spend series inside the same selected window. The
        # bars show approved purchases less approved returns, by invoice date.
        monthly_rows = conn.execute(
            """WITH docs AS (
                   SELECT COALESCE(s.invoice_date,s.uploaded_at::date) AS record_date,
                          CASE WHEN COALESCE(a.event_details->>'document_type','TAX_INVOICE')='TAX_CREDIT_NOTE'
                                    THEN -CASE WHEN COALESCE(li.item_count,0)>0 THEN li.return_total
                                               ELSE ABS(COALESCE(s.total_amount,0)) END
                               ELSE COALESCE(s.total_amount,0) END AS net_total
                   FROM public.AP_INVOICE_SUMMARY s
                   LEFT JOIN LATERAL (
                        SELECT COUNT(*) AS item_count,
                               ABS(COALESCE(SUM(COALESCE(i.line_total,0)),0)) AS return_total
                        FROM public.AP_INVOICE_ITEMS i WHERE i.invoice_id=s.invoice_id
                    ) li ON TRUE
                    LEFT JOIN LATERAL (
                       SELECT event_details FROM public.AP_INVOICE_AUDIT_LOG
                       WHERE invoice_id=s.invoice_id AND event_type='INVOICE_APPROVED_AND_SAVED'
                       ORDER BY created_at DESC LIMIT 1
                    ) a ON TRUE
                   WHERE COALESCE(s.deleted_flag,'N')<>'X'
                     AND NOT COALESCE(s.is_duplicate,FALSE)
                     AND NOT COALESCE(s.is_rejected,FALSE)
                     AND COALESCE(s.is_archived,FALSE)=FALSE
                     AND COALESCE(s.is_verified,FALSE)=TRUE
                     AND s.processing_status='PROCESSED'
               ), bounds AS (
                   SELECT
                     CASE WHEN %s='month' THEN date_trunc('month',CURRENT_DATE)::date
                          WHEN %s='quarter' THEN date_trunc('quarter',CURRENT_DATE)::date
                          WHEN %s='year' THEN date_trunc('year',CURRENT_DATE)::date
                          WHEN %s='custom' THEN COALESCE(%s::date,MIN(record_date))
                          ELSE MIN(record_date) END AS start_date,
                     CASE WHEN %s='custom' THEN COALESCE(%s::date,CURRENT_DATE)
                          ELSE CURRENT_DATE END AS end_date
                   FROM docs
               ), months AS (
                   SELECT generate_series(
                       date_trunc('month',COALESCE(start_date,CURRENT_DATE)),
                       date_trunc('month',COALESCE(end_date,CURRENT_DATE)),
                       INTERVAL '1 month'
                   ) AS month_start
                   FROM bounds
                   WHERE COALESCE(start_date,CURRENT_DATE)<=COALESCE(end_date,CURRENT_DATE)
               ), monthly_docs AS (
                   SELECT date_trunc('month',d.record_date) AS month_start,
                          SUM(d.net_total) AS amount
                   FROM docs d CROSS JOIN bounds b
                   WHERE d.record_date>=COALESCE(b.start_date,CURRENT_DATE)
                     AND d.record_date<=COALESCE(b.end_date,CURRENT_DATE)
                   GROUP BY 1
               )
               SELECT to_char(m.month_start,'Mon YYYY') AS label,
                      COALESCE(d.amount,0) AS amount
               FROM months m LEFT JOIN monthly_docs d USING(month_start)
               ORDER BY m.month_start""",
            (period, period, period, period, date_from, period, date_to),
        ).fetchall()
        values["monthly_spend"] = [{"label": r["label"], "amount": float(r["amount"] or 0)} for r in monthly_rows]
        return values

def recover_missing_credit_note_references() -> dict[str, int]:
    """Recover credit-note classification/reference from the already-saved TXT.

    Only an explicit Tax Credit Note marker plus a matching credit-note number
    permits changing the audit classification. Financial rows are never updated.
    """
    scanned = 0
    classified = 0
    references_recovered = 0
    with get_connection() as conn:
        rows = conn.execute(
            """SELECT s.invoice_id, s.invoice_number,
                      latest.event_details->>'document_type' AS document_type,
                      q.extracted_text
               FROM public.AP_INVOICE_SUMMARY s
               JOIN LATERAL (
                   SELECT a.event_details
                   FROM public.AP_INVOICE_AUDIT_LOG a
                   WHERE a.invoice_id=s.invoice_id
                     AND a.event_type='INVOICE_APPROVED_AND_SAVED'
                   ORDER BY a.created_at DESC LIMIT 1
               ) latest ON TRUE
               JOIN public.AP_UPLOAD_INTAKE_QUEUE q
                 ON q.intake_id::text=latest.event_details->>'intake_id'
               WHERE COALESCE(s.deleted_flag,'N')<>'X'
                 AND q.extracted_text ILIKE '%CREDIT NOTE%'
                 AND (
                     COALESCE(latest.event_details->>'document_type','')<>'TAX_CREDIT_NOTE'
                     OR NULLIF(BTRIM(latest.event_details->>'additional_reference_number'),'') IS NULL
                 )
               ORDER BY s.uploaded_at DESC"""
        ).fetchall()
        for row in rows:
            scanned += 1
            text_value = str(row.get("extracted_text") or "")
            if not re.search(r"TAX\s+CREDIT\s+NOTE|CREDIT\s+NOTE|CREDIT\s+MEMO", text_value, re.I):
                continue

            # Carrefour's TXT layout lists labels first and their colon-prefixed
            # values afterward: credit note number, order date, credit note date,
            # original invoice reference, reason.
            lines = text_value.splitlines()
            label_index = next(
                (idx for idx, line in enumerate(lines)
                 if re.search(r"Tax\s+Credit\s+Note\s+No\.?", line, re.I)),
                None
            )
            values = []
            if label_index is not None:
                for candidate_line in lines[label_index + 1:label_index + 18]:
                    match = re.fullmatch(r"\s*[:：]\s*(.*?)\s*", candidate_line)
                    if match and match.group(1):
                        values.append(match.group(1).strip())
                        if len(values) >= 5:
                            break

            credit_note_number = re.sub(r"[^A-Za-z0-9]", "", values[0]) if len(values) >= 1 else ""
            reference = re.sub(r"[^A-Za-z0-9]", "", values[3]) if len(values) >= 4 else ""
            registered_number = re.sub(r"[^A-Za-z0-9]", "", str(row.get("invoice_number") or ""))

            # Do not reclassify a different invoice merely because its TXT contains
            # credit-note wording. Require the extracted credit-note number to match.
            if not credit_note_number or not registered_number or credit_note_number != registered_number:
                continue

            updates = {}
            if str(row.get("document_type") or "").upper() != "TAX_CREDIT_NOTE":
                updates["document_type"] = "TAX_CREDIT_NOTE"
            if reference and len(reference) >= 6:
                updates["additional_reference_number"] = reference
            if not updates:
                continue

            conn.execute(
                """UPDATE public.AP_INVOICE_AUDIT_LOG
                   SET event_details=COALESCE(event_details,'{}'::jsonb) || %s::jsonb
                   WHERE invoice_id=%s
                     AND event_type='INVOICE_APPROVED_AND_SAVED'
                     AND created_at=(
                         SELECT MAX(a2.created_at)
                         FROM public.AP_INVOICE_AUDIT_LOG a2
                         WHERE a2.invoice_id=%s
                           AND a2.event_type='INVOICE_APPROVED_AND_SAVED'
                     )""",
                (json.dumps(updates), row["invoice_id"], row["invoice_id"]),
            )
            if "document_type" in updates:
                classified += 1
            if "additional_reference_number" in updates:
                references_recovered += 1
    return {
        "scanned": scanned,
        "classified_as_credit_note": classified,
        "references_recovered": references_recovered,
    }


def recover_missing_pending_credit_note_numbers() -> dict[str, int]:
    """Fill a missing pending credit-note number from its saved TXT only.

    This updates only AP_UPLOAD_INTAKE_QUEUE.extraction_result.fields for a pending
    intake. It never changes AP_INVOICE_SUMMARY, financial values, or invoice status.
    """
    scanned = 0
    recovered = 0
    with get_connection() as conn:
        rows = conn.execute(
            """SELECT intake_id, extracted_text, extraction_result
               FROM public.AP_UPLOAD_INTAKE_QUEUE
               WHERE processing_status NOT IN ('CLEARED','DELETED','COMPLETED')
                 AND extracted_text ILIKE '%TAX CREDIT NOTE%'
                 AND (
                     NULLIF(BTRIM(extraction_result->'fields'->>'invoice_number_candidate'),'') IS NULL
                     OR extraction_result->'fields'->>'invoice_number_candidate'='Invoice number pending'
                 )
               ORDER BY uploaded_at DESC"""
        ).fetchall()
        for row in rows:
            scanned += 1
            text_value = str(row.get("extracted_text") or "")
            lines = text_value.splitlines()
            credit_note_number = None
            for label_index, label_line in enumerate(lines):
                if re.fullmatch(r"\s*Tax\s+Credit\s+Note\s+No\.?\s*", label_line, re.I):
                    values = []
                    for value_line in lines[label_index + 1:label_index + 18]:
                        value_match = re.fullmatch(r"\s*[:：]\s*(.*?)\s*", value_line)
                        if value_match and value_match.group(1):
                            values.append(value_match.group(1).strip())
                            if len(values) >= 5:
                                break
                    if values:
                        candidate = re.sub(r"[^A-Za-z0-9]", "", values[0])
                        if candidate.isdigit() and len(candidate) >= 6:
                            credit_note_number = candidate
                    break
            if not credit_note_number:
                continue
            fields_patch = json.dumps({
                "invoice_number_candidate": credit_note_number,
                "document_type_candidate": "TAX_CREDIT_NOTE",
            })
            conn.execute(
                """UPDATE public.AP_UPLOAD_INTAKE_QUEUE
                   SET extraction_result=jsonb_set(
                       COALESCE(extraction_result,'{}'::jsonb),
                       '{fields}',
                       COALESCE(extraction_result->'fields','{}'::jsonb) || %s::jsonb,
                       TRUE
                   ),
                   updated_at=NOW()
                   WHERE intake_id=%s
                     AND processing_status NOT IN ('CLEARED','DELETED','COMPLETED')
                     AND (
                         NULLIF(BTRIM(extraction_result->'fields'->>'invoice_number_candidate'),'') IS NULL
                         OR extraction_result->'fields'->>'invoice_number_candidate'='Invoice number pending'
                     )""",
                (fields_patch, row["intake_id"]),
            )
            recovered += 1
    return {"scanned": scanned, "invoice_numbers_recovered": recovered}

                              THEN (f->>'vat_amount_candidate')::numeric END,
                         0
                     ) AS vat_amount,
                     COALESCE(t.total_amount,
                         CASE WHEN COALESCE(f->>'total_amount_candidate','') ~ '^-?[0-9]+([.][0-9]+)?                     q.uploaded_at::date AS record_date
                   FROM public.AP_UPLOAD_INTAKE_QUEUE q
                   CROSS JOIN LATERAL (SELECT COALESCE(q.extraction_result->'fields','{}'::jsonb) AS f) x
                   LEFT JOIN public.AP_INVOICE_TOTAL_AMT t ON t.intake_id=q.intake_id
                   LEFT JOIN (
                       SELECT intake_id, SUM(COALESCE(vat_amount,0)) AS vat_amount
                       FROM public.AP_INPUT_VAT GROUP BY intake_id
                   ) v ON v.intake_id=q.intake_id
                   WHERE q.processing_status='PENDING_REVIEW'
               ), filtered_pending AS (
                   SELECT * FROM pending_docs
                   WHERE (%s='all') OR
                         (%s='month' AND date_trunc('month',record_date)=date_trunc('month',CURRENT_DATE)) OR
                         (%s='quarter' AND date_trunc('quarter',record_date)=date_trunc('quarter',CURRENT_DATE)) OR
                         (%s='year' AND date_trunc('year',record_date)=date_trunc('year',CURRENT_DATE)) OR
                         (%s='custom' AND (%s::date IS NULL OR record_date >= %s::date)
                                        AND (%s::date IS NULL OR record_date <= %s::date))
               )
               SELECT
                 COALESCE(SUM(ABS(net_amount)) FILTER (WHERE document_type<>'TAX_CREDIT_NOTE'),0) AS pending_purchase_net,
                 COALESCE(SUM(ABS(vat_amount)) FILTER (WHERE document_type<>'TAX_CREDIT_NOTE'),0) AS pending_invoice_vat,
                 COALESCE(SUM(ABS(total_amount)) FILTER (WHERE document_type<>'TAX_CREDIT_NOTE'),0) AS pending_purchase_total,
                 COALESCE(SUM(ABS(net_amount)) FILTER (WHERE document_type='TAX_CREDIT_NOTE'),0) AS pending_return_net,
                 COALESCE(SUM(ABS(vat_amount)) FILTER (WHERE document_type='TAX_CREDIT_NOTE'),0) AS pending_return_vat,
                 COALESCE(SUM(ABS(total_amount)) FILTER (WHERE document_type='TAX_CREDIT_NOTE'),0) AS pending_return_total
               FROM filtered_pending""",
            (period, period, period, period, period,
             date_from, date_from, date_to, date_to),
        ).fetchone()

        # Include current pending-review OCR intake alongside approved AP invoices
        # in the VAT and Purchases-vs-Returns charts. This prevents a dashboard
        # containing only pending invoices from incorrectly displaying "No data".
        # Keep the two invoice states separately available to the dashboard.
        # invoice_vat is the approved/processed amount from AP_INVOICE_SUMMARY.
        values["approved_input_vat"] = float(values["invoice_vat"] or 0)
        values["pending_input_vat"] = float(pending_totals["pending_invoice_vat"] or 0)
        values["invoice_vat"] = values["approved_input_vat"] + values["pending_input_vat"]
        values["return_vat"] += float(pending_totals["pending_return_vat"] or 0)
        values["purchase_net"] += float(pending_totals["pending_purchase_net"] or 0)
        values["return_net"] += float(pending_totals["pending_return_net"] or 0)
        values["purchase_total"] += float(pending_totals["pending_purchase_total"] or 0)
        values["return_total"] += float(pending_totals["pending_return_total"] or 0)
        values["all_purchase_total"] = values["purchase_total"] + float(pending_totals["pending_purchase_total"] or 0)
        values["all_return_total"] = values["return_total"] + float(pending_totals["pending_return_total"] or 0)
        values["all_net_ap"] = values["all_purchase_total"] - values["all_return_total"]

        # Approval status is a current-state distribution, not an event count.
        # Undo Approval requeues the same intake as PENDING_REVIEW; DISTINCT ON
        # with priority prevents that invoice also being counted as REVERSED.
        status_rows = conn.execute(
            """WITH status_rows AS (
                   SELECT q.intake_id::text AS record_key, 'PENDING'::text AS status,
                          q.uploaded_at::date AS record_date, 1 AS priority
                   FROM public.AP_UPLOAD_INTAKE_QUEUE q
                   WHERE q.processing_status='PENDING_REVIEW'
                   UNION ALL
                   SELECT COALESCE(NULLIF(a.event_details->>'intake_id',''),s.invoice_id::text) AS record_key,
                          'APPROVED'::text AS status,
                          COALESCE(s.invoice_date,s.uploaded_at::date) AS record_date, 2 AS priority
                   FROM public.AP_INVOICE_SUMMARY s
                   LEFT JOIN LATERAL (
                       SELECT event_details FROM public.AP_INVOICE_AUDIT_LOG
                       WHERE invoice_id=s.invoice_id AND event_type='INVOICE_APPROVED_AND_SAVED'
                       ORDER BY created_at DESC LIMIT 1
                   ) a ON TRUE
                   WHERE s.approval_status='APPROVED'
                     AND COALESCE(s.deleted_flag,'N')<>'X'
                     AND NOT COALESCE(s.is_duplicate,FALSE)
                     AND NOT COALESCE(s.is_rejected,FALSE)
                     AND COALESCE(s.is_archived,FALSE)=FALSE
                   UNION ALL
                   SELECT COALESCE(NULLIF(r.event_details->>'intake_id',''),s.invoice_id::text) AS record_key,
                          'REVERSED'::text AS status,
                          COALESCE(s.invoice_date,s.uploaded_at::date) AS record_date, 3 AS priority
                   FROM public.AP_INVOICE_SUMMARY s
                   LEFT JOIN LATERAL (
                       SELECT event_details FROM public.AP_INVOICE_AUDIT_LOG
                       WHERE invoice_id=s.invoice_id AND event_type='APPROVAL_REVERSED'
                       ORDER BY created_at DESC LIMIT 1
                   ) r ON TRUE
                   WHERE s.approval_status='REVERSED'
                     AND NOT COALESCE(s.is_duplicate,FALSE)
                     AND NOT COALESCE(s.is_rejected,FALSE)
               ), current_status AS (
                   SELECT DISTINCT ON (record_key) record_key,status,record_date
                   FROM status_rows
                   ORDER BY record_key,priority
               ), filtered_status AS (
                   SELECT * FROM current_status
                   WHERE (%s='all') OR
                         (%s='month' AND date_trunc('month',record_date)=date_trunc('month',CURRENT_DATE)) OR
                         (%s='quarter' AND date_trunc('quarter',record_date)=date_trunc('quarter',CURRENT_DATE)) OR
                         (%s='year' AND date_trunc('year',record_date)=date_trunc('year',CURRENT_DATE)) OR
                         (%s='custom' AND (%s::date IS NULL OR record_date >= %s::date)
                                        AND (%s::date IS NULL OR record_date <= %s::date))
               )
               SELECT COUNT(*) FILTER (WHERE status='PENDING') AS pending,
                      COUNT(*) FILTER (WHERE status='APPROVED') AS approved,
                      COUNT(*) FILTER (WHERE status='REVERSED') AS reversed
               FROM filtered_status""",
            (period, period, period, period, period, date_from, date_from, date_to, date_to),
        ).fetchone()
        values["status_counts"] = {key: int(status_rows[key] or 0) for key in ("pending", "approved", "reversed")}

        # Build the monthly spend series inside the same selected window. The
        # bars show approved purchases less approved returns, by invoice date.
        monthly_rows = conn.execute(
            """WITH docs AS (
                   SELECT COALESCE(s.invoice_date,s.uploaded_at::date) AS record_date,
                          CASE WHEN COALESCE(a.event_details->>'document_type','TAX_INVOICE')='TAX_CREDIT_NOTE'
                                    THEN -CASE WHEN COALESCE(li.item_count,0)>0 THEN li.return_total
                                               ELSE ABS(COALESCE(s.total_amount,0)) END
                               ELSE COALESCE(s.total_amount,0) END AS net_total
                   FROM public.AP_INVOICE_SUMMARY s
                   LEFT JOIN LATERAL (
                        SELECT COUNT(*) AS item_count,
                               ABS(COALESCE(SUM(COALESCE(i.line_total,0)),0)) AS return_total
                        FROM public.AP_INVOICE_ITEMS i WHERE i.invoice_id=s.invoice_id
                    ) li ON TRUE
                    LEFT JOIN LATERAL (
                       SELECT event_details FROM public.AP_INVOICE_AUDIT_LOG
                       WHERE invoice_id=s.invoice_id AND event_type='INVOICE_APPROVED_AND_SAVED'
                       ORDER BY created_at DESC LIMIT 1
                    ) a ON TRUE
                   WHERE COALESCE(s.deleted_flag,'N')<>'X'
                     AND NOT COALESCE(s.is_duplicate,FALSE)
                     AND NOT COALESCE(s.is_rejected,FALSE)
                     AND COALESCE(s.is_archived,FALSE)=FALSE
                     AND COALESCE(s.is_verified,FALSE)=TRUE
                     AND s.processing_status='PROCESSED'
               ), bounds AS (
                   SELECT
                     CASE WHEN %s='month' THEN date_trunc('month',CURRENT_DATE)::date
                          WHEN %s='quarter' THEN date_trunc('quarter',CURRENT_DATE)::date
                          WHEN %s='year' THEN date_trunc('year',CURRENT_DATE)::date
                          WHEN %s='custom' THEN COALESCE(%s::date,MIN(record_date))
                          ELSE MIN(record_date) END AS start_date,
                     CASE WHEN %s='custom' THEN COALESCE(%s::date,CURRENT_DATE)
                          ELSE CURRENT_DATE END AS end_date
                   FROM docs
               ), months AS (
                   SELECT generate_series(
                       date_trunc('month',COALESCE(start_date,CURRENT_DATE)),
                       date_trunc('month',COALESCE(end_date,CURRENT_DATE)),
                       INTERVAL '1 month'
                   ) AS month_start
                   FROM bounds
                   WHERE COALESCE(start_date,CURRENT_DATE)<=COALESCE(end_date,CURRENT_DATE)
               ), monthly_docs AS (
                   SELECT date_trunc('month',d.record_date) AS month_start,
                          SUM(d.net_total) AS amount
                   FROM docs d CROSS JOIN bounds b
                   WHERE d.record_date>=COALESCE(b.start_date,CURRENT_DATE)
                     AND d.record_date<=COALESCE(b.end_date,CURRENT_DATE)
                   GROUP BY 1
               )
               SELECT to_char(m.month_start,'Mon YYYY') AS label,
                      COALESCE(d.amount,0) AS amount
               FROM months m LEFT JOIN monthly_docs d USING(month_start)
               ORDER BY m.month_start""",
            (period, period, period, period, date_from, period, date_to),
        ).fetchall()
        values["monthly_spend"] = [{"label": r["label"], "amount": float(r["amount"] or 0)} for r in monthly_rows]
        return values

def recover_missing_credit_note_references() -> dict[str, int]:
    """Recover credit-note classification/reference from the already-saved TXT.

    Only an explicit Tax Credit Note marker plus a matching credit-note number
    permits changing the audit classification. Financial rows are never updated.
    """
    scanned = 0
    classified = 0
    references_recovered = 0
    with get_connection() as conn:
        rows = conn.execute(
            """SELECT s.invoice_id, s.invoice_number,
                      latest.event_details->>'document_type' AS document_type,
                      q.extracted_text
               FROM public.AP_INVOICE_SUMMARY s
               JOIN LATERAL (
                   SELECT a.event_details
                   FROM public.AP_INVOICE_AUDIT_LOG a
                   WHERE a.invoice_id=s.invoice_id
                     AND a.event_type='INVOICE_APPROVED_AND_SAVED'
                   ORDER BY a.created_at DESC LIMIT 1
               ) latest ON TRUE
               JOIN public.AP_UPLOAD_INTAKE_QUEUE q
                 ON q.intake_id::text=latest.event_details->>'intake_id'
               WHERE COALESCE(s.deleted_flag,'N')<>'X'
                 AND q.extracted_text ILIKE '%CREDIT NOTE%'
                 AND (
                     COALESCE(latest.event_details->>'document_type','')<>'TAX_CREDIT_NOTE'
                     OR NULLIF(BTRIM(latest.event_details->>'additional_reference_number'),'') IS NULL
                 )
               ORDER BY s.uploaded_at DESC"""
        ).fetchall()
        for row in rows:
            scanned += 1
            text_value = str(row.get("extracted_text") or "")
            if not re.search(r"TAX\s+CREDIT\s+NOTE|CREDIT\s+NOTE|CREDIT\s+MEMO", text_value, re.I):
                continue

            # Carrefour's TXT layout lists labels first and their colon-prefixed
            # values afterward: credit note number, order date, credit note date,
            # original invoice reference, reason.
            lines = text_value.splitlines()
            label_index = next(
                (idx for idx, line in enumerate(lines)
                 if re.search(r"Tax\s+Credit\s+Note\s+No\.?", line, re.I)),
                None
            )
            values = []
            if label_index is not None:
                for candidate_line in lines[label_index + 1:label_index + 18]:
                    match = re.fullmatch(r"\s*[:：]\s*(.*?)\s*", candidate_line)
                    if match and match.group(1):
                        values.append(match.group(1).strip())
                        if len(values) >= 5:
                            break

            credit_note_number = re.sub(r"[^A-Za-z0-9]", "", values[0]) if len(values) >= 1 else ""
            reference = re.sub(r"[^A-Za-z0-9]", "", values[3]) if len(values) >= 4 else ""
            registered_number = re.sub(r"[^A-Za-z0-9]", "", str(row.get("invoice_number") or ""))

            # Do not reclassify a different invoice merely because its TXT contains
            # credit-note wording. Require the extracted credit-note number to match.
            if not credit_note_number or not registered_number or credit_note_number != registered_number:
                continue

            updates = {}
            if str(row.get("document_type") or "").upper() != "TAX_CREDIT_NOTE":
                updates["document_type"] = "TAX_CREDIT_NOTE"
            if reference and len(reference) >= 6:
                updates["additional_reference_number"] = reference
            if not updates:
                continue

            conn.execute(
                """UPDATE public.AP_INVOICE_AUDIT_LOG
                   SET event_details=COALESCE(event_details,'{}'::jsonb) || %s::jsonb
                   WHERE invoice_id=%s
                     AND event_type='INVOICE_APPROVED_AND_SAVED'
                     AND created_at=(
                         SELECT MAX(a2.created_at)
                         FROM public.AP_INVOICE_AUDIT_LOG a2
                         WHERE a2.invoice_id=%s
                           AND a2.event_type='INVOICE_APPROVED_AND_SAVED'
                     )""",
                (json.dumps(updates), row["invoice_id"], row["invoice_id"]),
            )
            if "document_type" in updates:
                classified += 1
            if "additional_reference_number" in updates:
                references_recovered += 1
    return {
        "scanned": scanned,
        "classified_as_credit_note": classified,
        "references_recovered": references_recovered,
    }


def recover_missing_pending_credit_note_numbers() -> dict[str, int]:
    """Fill a missing pending credit-note number from its saved TXT only.

    This updates only AP_UPLOAD_INTAKE_QUEUE.extraction_result.fields for a pending
    intake. It never changes AP_INVOICE_SUMMARY, financial values, or invoice status.
    """
    scanned = 0
    recovered = 0
    with get_connection() as conn:
        rows = conn.execute(
            """SELECT intake_id, extracted_text, extraction_result
               FROM public.AP_UPLOAD_INTAKE_QUEUE
               WHERE processing_status NOT IN ('CLEARED','DELETED','COMPLETED')
                 AND extracted_text ILIKE '%TAX CREDIT NOTE%'
                 AND (
                     NULLIF(BTRIM(extraction_result->'fields'->>'invoice_number_candidate'),'') IS NULL
                     OR extraction_result->'fields'->>'invoice_number_candidate'='Invoice number pending'
                 )
               ORDER BY uploaded_at DESC"""
        ).fetchall()
        for row in rows:
            scanned += 1
            text_value = str(row.get("extracted_text") or "")
            lines = text_value.splitlines()
            credit_note_number = None
            for label_index, label_line in enumerate(lines):
                if re.fullmatch(r"\s*Tax\s+Credit\s+Note\s+No\.?\s*", label_line, re.I):
                    values = []
                    for value_line in lines[label_index + 1:label_index + 18]:
                        value_match = re.fullmatch(r"\s*[:：]\s*(.*?)\s*", value_line)
                        if value_match and value_match.group(1):
                            values.append(value_match.group(1).strip())
                            if len(values) >= 5:
                                break
                    if values:
                        candidate = re.sub(r"[^A-Za-z0-9]", "", values[0])
                        if candidate.isdigit() and len(candidate) >= 6:
                            credit_note_number = candidate
                    break
            if not credit_note_number:
                continue
            fields_patch = json.dumps({
                "invoice_number_candidate": credit_note_number,
                "document_type_candidate": "TAX_CREDIT_NOTE",
            })
            conn.execute(
                """UPDATE public.AP_UPLOAD_INTAKE_QUEUE
                   SET extraction_result=jsonb_set(
                       COALESCE(extraction_result,'{}'::jsonb),
                       '{fields}',
                       COALESCE(extraction_result->'fields','{}'::jsonb) || %s::jsonb,
                       TRUE
                   ),
                   updated_at=NOW()
                   WHERE intake_id=%s
                     AND processing_status NOT IN ('CLEARED','DELETED','COMPLETED')
                     AND (
                         NULLIF(BTRIM(extraction_result->'fields'->>'invoice_number_candidate'),'') IS NULL
                         OR extraction_result->'fields'->>'invoice_number_candidate'='Invoice number pending'
                     )""",
                (fields_patch, row["intake_id"]),
            )
            recovered += 1
    return {"scanned": scanned, "invoice_numbers_recovered": recovered}

                              THEN (f->>'total_amount_candidate')::numeric END,
                         COALESCE(t.net_amount,
                             CASE WHEN COALESCE(f->>'net_amount_candidate','') ~ '^-?[0-9]+([.][0-9]+)?                     q.uploaded_at::date AS record_date
                   FROM public.AP_UPLOAD_INTAKE_QUEUE q
                   CROSS JOIN LATERAL (SELECT COALESCE(q.extraction_result->'fields','{}'::jsonb) AS f) x
                   LEFT JOIN public.AP_INVOICE_TOTAL_AMT t ON t.intake_id=q.intake_id
                   LEFT JOIN (
                       SELECT intake_id, SUM(COALESCE(vat_amount,0)) AS vat_amount
                       FROM public.AP_INPUT_VAT GROUP BY intake_id
                   ) v ON v.intake_id=q.intake_id
                   WHERE q.processing_status='PENDING_REVIEW'
               ), filtered_pending AS (
                   SELECT * FROM pending_docs
                   WHERE (%s='all') OR
                         (%s='month' AND date_trunc('month',record_date)=date_trunc('month',CURRENT_DATE)) OR
                         (%s='quarter' AND date_trunc('quarter',record_date)=date_trunc('quarter',CURRENT_DATE)) OR
                         (%s='year' AND date_trunc('year',record_date)=date_trunc('year',CURRENT_DATE)) OR
                         (%s='custom' AND (%s::date IS NULL OR record_date >= %s::date)
                                        AND (%s::date IS NULL OR record_date <= %s::date))
               )
               SELECT
                 COALESCE(SUM(ABS(net_amount)) FILTER (WHERE document_type<>'TAX_CREDIT_NOTE'),0) AS pending_purchase_net,
                 COALESCE(SUM(ABS(vat_amount)) FILTER (WHERE document_type<>'TAX_CREDIT_NOTE'),0) AS pending_invoice_vat,
                 COALESCE(SUM(ABS(total_amount)) FILTER (WHERE document_type<>'TAX_CREDIT_NOTE'),0) AS pending_purchase_total,
                 COALESCE(SUM(ABS(net_amount)) FILTER (WHERE document_type='TAX_CREDIT_NOTE'),0) AS pending_return_net,
                 COALESCE(SUM(ABS(vat_amount)) FILTER (WHERE document_type='TAX_CREDIT_NOTE'),0) AS pending_return_vat,
                 COALESCE(SUM(ABS(total_amount)) FILTER (WHERE document_type='TAX_CREDIT_NOTE'),0) AS pending_return_total
               FROM filtered_pending""",
            (period, period, period, period, period,
             date_from, date_from, date_to, date_to),
        ).fetchone()

        # Include current pending-review OCR intake alongside approved AP invoices
        # in the VAT and Purchases-vs-Returns charts. This prevents a dashboard
        # containing only pending invoices from incorrectly displaying "No data".
        # Keep the two invoice states separately available to the dashboard.
        # invoice_vat is the approved/processed amount from AP_INVOICE_SUMMARY.
        values["approved_input_vat"] = float(values["invoice_vat"] or 0)
        values["pending_input_vat"] = float(pending_totals["pending_invoice_vat"] or 0)
        values["invoice_vat"] = values["approved_input_vat"] + values["pending_input_vat"]
        values["return_vat"] += float(pending_totals["pending_return_vat"] or 0)
        values["purchase_net"] += float(pending_totals["pending_purchase_net"] or 0)
        values["return_net"] += float(pending_totals["pending_return_net"] or 0)
        values["purchase_total"] += float(pending_totals["pending_purchase_total"] or 0)
        values["return_total"] += float(pending_totals["pending_return_total"] or 0)
        values["all_purchase_total"] = values["purchase_total"] + float(pending_totals["pending_purchase_total"] or 0)
        values["all_return_total"] = values["return_total"] + float(pending_totals["pending_return_total"] or 0)
        values["all_net_ap"] = values["all_purchase_total"] - values["all_return_total"]

        # Approval status is a current-state distribution, not an event count.
        # Undo Approval requeues the same intake as PENDING_REVIEW; DISTINCT ON
        # with priority prevents that invoice also being counted as REVERSED.
        status_rows = conn.execute(
            """WITH status_rows AS (
                   SELECT q.intake_id::text AS record_key, 'PENDING'::text AS status,
                          q.uploaded_at::date AS record_date, 1 AS priority
                   FROM public.AP_UPLOAD_INTAKE_QUEUE q
                   WHERE q.processing_status='PENDING_REVIEW'
                   UNION ALL
                   SELECT COALESCE(NULLIF(a.event_details->>'intake_id',''),s.invoice_id::text) AS record_key,
                          'APPROVED'::text AS status,
                          COALESCE(s.invoice_date,s.uploaded_at::date) AS record_date, 2 AS priority
                   FROM public.AP_INVOICE_SUMMARY s
                   LEFT JOIN LATERAL (
                       SELECT event_details FROM public.AP_INVOICE_AUDIT_LOG
                       WHERE invoice_id=s.invoice_id AND event_type='INVOICE_APPROVED_AND_SAVED'
                       ORDER BY created_at DESC LIMIT 1
                   ) a ON TRUE
                   WHERE s.approval_status='APPROVED'
                     AND COALESCE(s.deleted_flag,'N')<>'X'
                     AND NOT COALESCE(s.is_duplicate,FALSE)
                     AND NOT COALESCE(s.is_rejected,FALSE)
                     AND COALESCE(s.is_archived,FALSE)=FALSE
                   UNION ALL
                   SELECT COALESCE(NULLIF(r.event_details->>'intake_id',''),s.invoice_id::text) AS record_key,
                          'REVERSED'::text AS status,
                          COALESCE(s.invoice_date,s.uploaded_at::date) AS record_date, 3 AS priority
                   FROM public.AP_INVOICE_SUMMARY s
                   LEFT JOIN LATERAL (
                       SELECT event_details FROM public.AP_INVOICE_AUDIT_LOG
                       WHERE invoice_id=s.invoice_id AND event_type='APPROVAL_REVERSED'
                       ORDER BY created_at DESC LIMIT 1
                   ) r ON TRUE
                   WHERE s.approval_status='REVERSED'
                     AND NOT COALESCE(s.is_duplicate,FALSE)
                     AND NOT COALESCE(s.is_rejected,FALSE)
               ), current_status AS (
                   SELECT DISTINCT ON (record_key) record_key,status,record_date
                   FROM status_rows
                   ORDER BY record_key,priority
               ), filtered_status AS (
                   SELECT * FROM current_status
                   WHERE (%s='all') OR
                         (%s='month' AND date_trunc('month',record_date)=date_trunc('month',CURRENT_DATE)) OR
                         (%s='quarter' AND date_trunc('quarter',record_date)=date_trunc('quarter',CURRENT_DATE)) OR
                         (%s='year' AND date_trunc('year',record_date)=date_trunc('year',CURRENT_DATE)) OR
                         (%s='custom' AND (%s::date IS NULL OR record_date >= %s::date)
                                        AND (%s::date IS NULL OR record_date <= %s::date))
               )
               SELECT COUNT(*) FILTER (WHERE status='PENDING') AS pending,
                      COUNT(*) FILTER (WHERE status='APPROVED') AS approved,
                      COUNT(*) FILTER (WHERE status='REVERSED') AS reversed
               FROM filtered_status""",
            (period, period, period, period, period, date_from, date_from, date_to, date_to),
        ).fetchone()
        values["status_counts"] = {key: int(status_rows[key] or 0) for key in ("pending", "approved", "reversed")}

        # Build the monthly spend series inside the same selected window. The
        # bars show approved purchases less approved returns, by invoice date.
        monthly_rows = conn.execute(
            """WITH docs AS (
                   SELECT COALESCE(s.invoice_date,s.uploaded_at::date) AS record_date,
                          CASE WHEN COALESCE(a.event_details->>'document_type','TAX_INVOICE')='TAX_CREDIT_NOTE'
                                    THEN -CASE WHEN COALESCE(li.item_count,0)>0 THEN li.return_total
                                               ELSE ABS(COALESCE(s.total_amount,0)) END
                               ELSE COALESCE(s.total_amount,0) END AS net_total
                   FROM public.AP_INVOICE_SUMMARY s
                   LEFT JOIN LATERAL (
                        SELECT COUNT(*) AS item_count,
                               ABS(COALESCE(SUM(COALESCE(i.line_total,0)),0)) AS return_total
                        FROM public.AP_INVOICE_ITEMS i WHERE i.invoice_id=s.invoice_id
                    ) li ON TRUE
                    LEFT JOIN LATERAL (
                       SELECT event_details FROM public.AP_INVOICE_AUDIT_LOG
                       WHERE invoice_id=s.invoice_id AND event_type='INVOICE_APPROVED_AND_SAVED'
                       ORDER BY created_at DESC LIMIT 1
                    ) a ON TRUE
                   WHERE COALESCE(s.deleted_flag,'N')<>'X'
                     AND NOT COALESCE(s.is_duplicate,FALSE)
                     AND NOT COALESCE(s.is_rejected,FALSE)
                     AND COALESCE(s.is_archived,FALSE)=FALSE
                     AND COALESCE(s.is_verified,FALSE)=TRUE
                     AND s.processing_status='PROCESSED'
               ), bounds AS (
                   SELECT
                     CASE WHEN %s='month' THEN date_trunc('month',CURRENT_DATE)::date
                          WHEN %s='quarter' THEN date_trunc('quarter',CURRENT_DATE)::date
                          WHEN %s='year' THEN date_trunc('year',CURRENT_DATE)::date
                          WHEN %s='custom' THEN COALESCE(%s::date,MIN(record_date))
                          ELSE MIN(record_date) END AS start_date,
                     CASE WHEN %s='custom' THEN COALESCE(%s::date,CURRENT_DATE)
                          ELSE CURRENT_DATE END AS end_date
                   FROM docs
               ), months AS (
                   SELECT generate_series(
                       date_trunc('month',COALESCE(start_date,CURRENT_DATE)),
                       date_trunc('month',COALESCE(end_date,CURRENT_DATE)),
                       INTERVAL '1 month'
                   ) AS month_start
                   FROM bounds
                   WHERE COALESCE(start_date,CURRENT_DATE)<=COALESCE(end_date,CURRENT_DATE)
               ), monthly_docs AS (
                   SELECT date_trunc('month',d.record_date) AS month_start,
                          SUM(d.net_total) AS amount
                   FROM docs d CROSS JOIN bounds b
                   WHERE d.record_date>=COALESCE(b.start_date,CURRENT_DATE)
                     AND d.record_date<=COALESCE(b.end_date,CURRENT_DATE)
                   GROUP BY 1
               )
               SELECT to_char(m.month_start,'Mon YYYY') AS label,
                      COALESCE(d.amount,0) AS amount
               FROM months m LEFT JOIN monthly_docs d USING(month_start)
               ORDER BY m.month_start""",
            (period, period, period, period, date_from, period, date_to),
        ).fetchall()
        values["monthly_spend"] = [{"label": r["label"], "amount": float(r["amount"] or 0)} for r in monthly_rows]
        return values

def recover_missing_credit_note_references() -> dict[str, int]:
    """Recover credit-note classification/reference from the already-saved TXT.

    Only an explicit Tax Credit Note marker plus a matching credit-note number
    permits changing the audit classification. Financial rows are never updated.
    """
    scanned = 0
    classified = 0
    references_recovered = 0
    with get_connection() as conn:
        rows = conn.execute(
            """SELECT s.invoice_id, s.invoice_number,
                      latest.event_details->>'document_type' AS document_type,
                      q.extracted_text
               FROM public.AP_INVOICE_SUMMARY s
               JOIN LATERAL (
                   SELECT a.event_details
                   FROM public.AP_INVOICE_AUDIT_LOG a
                   WHERE a.invoice_id=s.invoice_id
                     AND a.event_type='INVOICE_APPROVED_AND_SAVED'
                   ORDER BY a.created_at DESC LIMIT 1
               ) latest ON TRUE
               JOIN public.AP_UPLOAD_INTAKE_QUEUE q
                 ON q.intake_id::text=latest.event_details->>'intake_id'
               WHERE COALESCE(s.deleted_flag,'N')<>'X'
                 AND q.extracted_text ILIKE '%CREDIT NOTE%'
                 AND (
                     COALESCE(latest.event_details->>'document_type','')<>'TAX_CREDIT_NOTE'
                     OR NULLIF(BTRIM(latest.event_details->>'additional_reference_number'),'') IS NULL
                 )
               ORDER BY s.uploaded_at DESC"""
        ).fetchall()
        for row in rows:
            scanned += 1
            text_value = str(row.get("extracted_text") or "")
            if not re.search(r"TAX\s+CREDIT\s+NOTE|CREDIT\s+NOTE|CREDIT\s+MEMO", text_value, re.I):
                continue

            # Carrefour's TXT layout lists labels first and their colon-prefixed
            # values afterward: credit note number, order date, credit note date,
            # original invoice reference, reason.
            lines = text_value.splitlines()
            label_index = next(
                (idx for idx, line in enumerate(lines)
                 if re.search(r"Tax\s+Credit\s+Note\s+No\.?", line, re.I)),
                None
            )
            values = []
            if label_index is not None:
                for candidate_line in lines[label_index + 1:label_index + 18]:
                    match = re.fullmatch(r"\s*[:：]\s*(.*?)\s*", candidate_line)
                    if match and match.group(1):
                        values.append(match.group(1).strip())
                        if len(values) >= 5:
                            break

            credit_note_number = re.sub(r"[^A-Za-z0-9]", "", values[0]) if len(values) >= 1 else ""
            reference = re.sub(r"[^A-Za-z0-9]", "", values[3]) if len(values) >= 4 else ""
            registered_number = re.sub(r"[^A-Za-z0-9]", "", str(row.get("invoice_number") or ""))

            # Do not reclassify a different invoice merely because its TXT contains
            # credit-note wording. Require the extracted credit-note number to match.
            if not credit_note_number or not registered_number or credit_note_number != registered_number:
                continue

            updates = {}
            if str(row.get("document_type") or "").upper() != "TAX_CREDIT_NOTE":
                updates["document_type"] = "TAX_CREDIT_NOTE"
            if reference and len(reference) >= 6:
                updates["additional_reference_number"] = reference
            if not updates:
                continue

            conn.execute(
                """UPDATE public.AP_INVOICE_AUDIT_LOG
                   SET event_details=COALESCE(event_details,'{}'::jsonb) || %s::jsonb
                   WHERE invoice_id=%s
                     AND event_type='INVOICE_APPROVED_AND_SAVED'
                     AND created_at=(
                         SELECT MAX(a2.created_at)
                         FROM public.AP_INVOICE_AUDIT_LOG a2
                         WHERE a2.invoice_id=%s
                           AND a2.event_type='INVOICE_APPROVED_AND_SAVED'
                     )""",
                (json.dumps(updates), row["invoice_id"], row["invoice_id"]),
            )
            if "document_type" in updates:
                classified += 1
            if "additional_reference_number" in updates:
                references_recovered += 1
    return {
        "scanned": scanned,
        "classified_as_credit_note": classified,
        "references_recovered": references_recovered,
    }


def recover_missing_pending_credit_note_numbers() -> dict[str, int]:
    """Fill a missing pending credit-note number from its saved TXT only.

    This updates only AP_UPLOAD_INTAKE_QUEUE.extraction_result.fields for a pending
    intake. It never changes AP_INVOICE_SUMMARY, financial values, or invoice status.
    """
    scanned = 0
    recovered = 0
    with get_connection() as conn:
        rows = conn.execute(
            """SELECT intake_id, extracted_text, extraction_result
               FROM public.AP_UPLOAD_INTAKE_QUEUE
               WHERE processing_status NOT IN ('CLEARED','DELETED','COMPLETED')
                 AND extracted_text ILIKE '%TAX CREDIT NOTE%'
                 AND (
                     NULLIF(BTRIM(extraction_result->'fields'->>'invoice_number_candidate'),'') IS NULL
                     OR extraction_result->'fields'->>'invoice_number_candidate'='Invoice number pending'
                 )
               ORDER BY uploaded_at DESC"""
        ).fetchall()
        for row in rows:
            scanned += 1
            text_value = str(row.get("extracted_text") or "")
            lines = text_value.splitlines()
            credit_note_number = None
            for label_index, label_line in enumerate(lines):
                if re.fullmatch(r"\s*Tax\s+Credit\s+Note\s+No\.?\s*", label_line, re.I):
                    values = []
                    for value_line in lines[label_index + 1:label_index + 18]:
                        value_match = re.fullmatch(r"\s*[:：]\s*(.*?)\s*", value_line)
                        if value_match and value_match.group(1):
                            values.append(value_match.group(1).strip())
                            if len(values) >= 5:
                                break
                    if values:
                        candidate = re.sub(r"[^A-Za-z0-9]", "", values[0])
                        if candidate.isdigit() and len(candidate) >= 6:
                            credit_note_number = candidate
                    break
            if not credit_note_number:
                continue
            fields_patch = json.dumps({
                "invoice_number_candidate": credit_note_number,
                "document_type_candidate": "TAX_CREDIT_NOTE",
            })
            conn.execute(
                """UPDATE public.AP_UPLOAD_INTAKE_QUEUE
                   SET extraction_result=jsonb_set(
                       COALESCE(extraction_result,'{}'::jsonb),
                       '{fields}',
                       COALESCE(extraction_result->'fields','{}'::jsonb) || %s::jsonb,
                       TRUE
                   ),
                   updated_at=NOW()
                   WHERE intake_id=%s
                     AND processing_status NOT IN ('CLEARED','DELETED','COMPLETED')
                     AND (
                         NULLIF(BTRIM(extraction_result->'fields'->>'invoice_number_candidate'),'') IS NULL
                         OR extraction_result->'fields'->>'invoice_number_candidate'='Invoice number pending'
                     )""",
                (fields_patch, row["intake_id"]),
            )
            recovered += 1
    return {"scanned": scanned, "invoice_numbers_recovered": recovered}

                                  THEN (f->>'net_amount_candidate')::numeric END,
                             0
                         ) + COALESCE(v.vat_amount,t.vat_amount,
                             CASE WHEN COALESCE(f->>'vat_amount_candidate','') ~ '^-?[0-9]+([.][0-9]+)?                     q.uploaded_at::date AS record_date
                   FROM public.AP_UPLOAD_INTAKE_QUEUE q
                   CROSS JOIN LATERAL (SELECT COALESCE(q.extraction_result->'fields','{}'::jsonb) AS f) x
                   LEFT JOIN public.AP_INVOICE_TOTAL_AMT t ON t.intake_id=q.intake_id
                   LEFT JOIN (
                       SELECT intake_id, SUM(COALESCE(vat_amount,0)) AS vat_amount
                       FROM public.AP_INPUT_VAT GROUP BY intake_id
                   ) v ON v.intake_id=q.intake_id
                   WHERE q.processing_status='PENDING_REVIEW'
               ), filtered_pending AS (
                   SELECT * FROM pending_docs
                   WHERE (%s='all') OR
                         (%s='month' AND date_trunc('month',record_date)=date_trunc('month',CURRENT_DATE)) OR
                         (%s='quarter' AND date_trunc('quarter',record_date)=date_trunc('quarter',CURRENT_DATE)) OR
                         (%s='year' AND date_trunc('year',record_date)=date_trunc('year',CURRENT_DATE)) OR
                         (%s='custom' AND (%s::date IS NULL OR record_date >= %s::date)
                                        AND (%s::date IS NULL OR record_date <= %s::date))
               )
               SELECT
                 COALESCE(SUM(ABS(net_amount)) FILTER (WHERE document_type<>'TAX_CREDIT_NOTE'),0) AS pending_purchase_net,
                 COALESCE(SUM(ABS(vat_amount)) FILTER (WHERE document_type<>'TAX_CREDIT_NOTE'),0) AS pending_invoice_vat,
                 COALESCE(SUM(ABS(total_amount)) FILTER (WHERE document_type<>'TAX_CREDIT_NOTE'),0) AS pending_purchase_total,
                 COALESCE(SUM(ABS(net_amount)) FILTER (WHERE document_type='TAX_CREDIT_NOTE'),0) AS pending_return_net,
                 COALESCE(SUM(ABS(vat_amount)) FILTER (WHERE document_type='TAX_CREDIT_NOTE'),0) AS pending_return_vat,
                 COALESCE(SUM(ABS(total_amount)) FILTER (WHERE document_type='TAX_CREDIT_NOTE'),0) AS pending_return_total
               FROM filtered_pending""",
            (period, period, period, period, period,
             date_from, date_from, date_to, date_to),
        ).fetchone()

        # Include current pending-review OCR intake alongside approved AP invoices
        # in the VAT and Purchases-vs-Returns charts. This prevents a dashboard
        # containing only pending invoices from incorrectly displaying "No data".
        # Keep the two invoice states separately available to the dashboard.
        # invoice_vat is the approved/processed amount from AP_INVOICE_SUMMARY.
        values["approved_input_vat"] = float(values["invoice_vat"] or 0)
        values["pending_input_vat"] = float(pending_totals["pending_invoice_vat"] or 0)
        values["invoice_vat"] = values["approved_input_vat"] + values["pending_input_vat"]
        values["return_vat"] += float(pending_totals["pending_return_vat"] or 0)
        values["purchase_net"] += float(pending_totals["pending_purchase_net"] or 0)
        values["return_net"] += float(pending_totals["pending_return_net"] or 0)
        values["purchase_total"] += float(pending_totals["pending_purchase_total"] or 0)
        values["return_total"] += float(pending_totals["pending_return_total"] or 0)
        values["all_purchase_total"] = values["purchase_total"] + float(pending_totals["pending_purchase_total"] or 0)
        values["all_return_total"] = values["return_total"] + float(pending_totals["pending_return_total"] or 0)
        values["all_net_ap"] = values["all_purchase_total"] - values["all_return_total"]

        # Approval status is a current-state distribution, not an event count.
        # Undo Approval requeues the same intake as PENDING_REVIEW; DISTINCT ON
        # with priority prevents that invoice also being counted as REVERSED.
        status_rows = conn.execute(
            """WITH status_rows AS (
                   SELECT q.intake_id::text AS record_key, 'PENDING'::text AS status,
                          q.uploaded_at::date AS record_date, 1 AS priority
                   FROM public.AP_UPLOAD_INTAKE_QUEUE q
                   WHERE q.processing_status='PENDING_REVIEW'
                   UNION ALL
                   SELECT COALESCE(NULLIF(a.event_details->>'intake_id',''),s.invoice_id::text) AS record_key,
                          'APPROVED'::text AS status,
                          COALESCE(s.invoice_date,s.uploaded_at::date) AS record_date, 2 AS priority
                   FROM public.AP_INVOICE_SUMMARY s
                   LEFT JOIN LATERAL (
                       SELECT event_details FROM public.AP_INVOICE_AUDIT_LOG
                       WHERE invoice_id=s.invoice_id AND event_type='INVOICE_APPROVED_AND_SAVED'
                       ORDER BY created_at DESC LIMIT 1
                   ) a ON TRUE
                   WHERE s.approval_status='APPROVED'
                     AND COALESCE(s.deleted_flag,'N')<>'X'
                     AND NOT COALESCE(s.is_duplicate,FALSE)
                     AND NOT COALESCE(s.is_rejected,FALSE)
                     AND COALESCE(s.is_archived,FALSE)=FALSE
                   UNION ALL
                   SELECT COALESCE(NULLIF(r.event_details->>'intake_id',''),s.invoice_id::text) AS record_key,
                          'REVERSED'::text AS status,
                          COALESCE(s.invoice_date,s.uploaded_at::date) AS record_date, 3 AS priority
                   FROM public.AP_INVOICE_SUMMARY s
                   LEFT JOIN LATERAL (
                       SELECT event_details FROM public.AP_INVOICE_AUDIT_LOG
                       WHERE invoice_id=s.invoice_id AND event_type='APPROVAL_REVERSED'
                       ORDER BY created_at DESC LIMIT 1
                   ) r ON TRUE
                   WHERE s.approval_status='REVERSED'
                     AND NOT COALESCE(s.is_duplicate,FALSE)
                     AND NOT COALESCE(s.is_rejected,FALSE)
               ), current_status AS (
                   SELECT DISTINCT ON (record_key) record_key,status,record_date
                   FROM status_rows
                   ORDER BY record_key,priority
               ), filtered_status AS (
                   SELECT * FROM current_status
                   WHERE (%s='all') OR
                         (%s='month' AND date_trunc('month',record_date)=date_trunc('month',CURRENT_DATE)) OR
                         (%s='quarter' AND date_trunc('quarter',record_date)=date_trunc('quarter',CURRENT_DATE)) OR
                         (%s='year' AND date_trunc('year',record_date)=date_trunc('year',CURRENT_DATE)) OR
                         (%s='custom' AND (%s::date IS NULL OR record_date >= %s::date)
                                        AND (%s::date IS NULL OR record_date <= %s::date))
               )
               SELECT COUNT(*) FILTER (WHERE status='PENDING') AS pending,
                      COUNT(*) FILTER (WHERE status='APPROVED') AS approved,
                      COUNT(*) FILTER (WHERE status='REVERSED') AS reversed
               FROM filtered_status""",
            (period, period, period, period, period, date_from, date_from, date_to, date_to),
        ).fetchone()
        values["status_counts"] = {key: int(status_rows[key] or 0) for key in ("pending", "approved", "reversed")}

        # Build the monthly spend series inside the same selected window. The
        # bars show approved purchases less approved returns, by invoice date.
        monthly_rows = conn.execute(
            """WITH docs AS (
                   SELECT COALESCE(s.invoice_date,s.uploaded_at::date) AS record_date,
                          CASE WHEN COALESCE(a.event_details->>'document_type','TAX_INVOICE')='TAX_CREDIT_NOTE'
                                    THEN -CASE WHEN COALESCE(li.item_count,0)>0 THEN li.return_total
                                               ELSE ABS(COALESCE(s.total_amount,0)) END
                               ELSE COALESCE(s.total_amount,0) END AS net_total
                   FROM public.AP_INVOICE_SUMMARY s
                   LEFT JOIN LATERAL (
                        SELECT COUNT(*) AS item_count,
                               ABS(COALESCE(SUM(COALESCE(i.line_total,0)),0)) AS return_total
                        FROM public.AP_INVOICE_ITEMS i WHERE i.invoice_id=s.invoice_id
                    ) li ON TRUE
                    LEFT JOIN LATERAL (
                       SELECT event_details FROM public.AP_INVOICE_AUDIT_LOG
                       WHERE invoice_id=s.invoice_id AND event_type='INVOICE_APPROVED_AND_SAVED'
                       ORDER BY created_at DESC LIMIT 1
                    ) a ON TRUE
                   WHERE COALESCE(s.deleted_flag,'N')<>'X'
                     AND NOT COALESCE(s.is_duplicate,FALSE)
                     AND NOT COALESCE(s.is_rejected,FALSE)
                     AND COALESCE(s.is_archived,FALSE)=FALSE
                     AND COALESCE(s.is_verified,FALSE)=TRUE
                     AND s.processing_status='PROCESSED'
               ), bounds AS (
                   SELECT
                     CASE WHEN %s='month' THEN date_trunc('month',CURRENT_DATE)::date
                          WHEN %s='quarter' THEN date_trunc('quarter',CURRENT_DATE)::date
                          WHEN %s='year' THEN date_trunc('year',CURRENT_DATE)::date
                          WHEN %s='custom' THEN COALESCE(%s::date,MIN(record_date))
                          ELSE MIN(record_date) END AS start_date,
                     CASE WHEN %s='custom' THEN COALESCE(%s::date,CURRENT_DATE)
                          ELSE CURRENT_DATE END AS end_date
                   FROM docs
               ), months AS (
                   SELECT generate_series(
                       date_trunc('month',COALESCE(start_date,CURRENT_DATE)),
                       date_trunc('month',COALESCE(end_date,CURRENT_DATE)),
                       INTERVAL '1 month'
                   ) AS month_start
                   FROM bounds
                   WHERE COALESCE(start_date,CURRENT_DATE)<=COALESCE(end_date,CURRENT_DATE)
               ), monthly_docs AS (
                   SELECT date_trunc('month',d.record_date) AS month_start,
                          SUM(d.net_total) AS amount
                   FROM docs d CROSS JOIN bounds b
                   WHERE d.record_date>=COALESCE(b.start_date,CURRENT_DATE)
                     AND d.record_date<=COALESCE(b.end_date,CURRENT_DATE)
                   GROUP BY 1
               )
               SELECT to_char(m.month_start,'Mon YYYY') AS label,
                      COALESCE(d.amount,0) AS amount
               FROM months m LEFT JOIN monthly_docs d USING(month_start)
               ORDER BY m.month_start""",
            (period, period, period, period, date_from, period, date_to),
        ).fetchall()
        values["monthly_spend"] = [{"label": r["label"], "amount": float(r["amount"] or 0)} for r in monthly_rows]
        return values

def recover_missing_credit_note_references() -> dict[str, int]:
    """Recover credit-note classification/reference from the already-saved TXT.

    Only an explicit Tax Credit Note marker plus a matching credit-note number
    permits changing the audit classification. Financial rows are never updated.
    """
    scanned = 0
    classified = 0
    references_recovered = 0
    with get_connection() as conn:
        rows = conn.execute(
            """SELECT s.invoice_id, s.invoice_number,
                      latest.event_details->>'document_type' AS document_type,
                      q.extracted_text
               FROM public.AP_INVOICE_SUMMARY s
               JOIN LATERAL (
                   SELECT a.event_details
                   FROM public.AP_INVOICE_AUDIT_LOG a
                   WHERE a.invoice_id=s.invoice_id
                     AND a.event_type='INVOICE_APPROVED_AND_SAVED'
                   ORDER BY a.created_at DESC LIMIT 1
               ) latest ON TRUE
               JOIN public.AP_UPLOAD_INTAKE_QUEUE q
                 ON q.intake_id::text=latest.event_details->>'intake_id'
               WHERE COALESCE(s.deleted_flag,'N')<>'X'
                 AND q.extracted_text ILIKE '%CREDIT NOTE%'
                 AND (
                     COALESCE(latest.event_details->>'document_type','')<>'TAX_CREDIT_NOTE'
                     OR NULLIF(BTRIM(latest.event_details->>'additional_reference_number'),'') IS NULL
                 )
               ORDER BY s.uploaded_at DESC"""
        ).fetchall()
        for row in rows:
            scanned += 1
            text_value = str(row.get("extracted_text") or "")
            if not re.search(r"TAX\s+CREDIT\s+NOTE|CREDIT\s+NOTE|CREDIT\s+MEMO", text_value, re.I):
                continue

            # Carrefour's TXT layout lists labels first and their colon-prefixed
            # values afterward: credit note number, order date, credit note date,
            # original invoice reference, reason.
            lines = text_value.splitlines()
            label_index = next(
                (idx for idx, line in enumerate(lines)
                 if re.search(r"Tax\s+Credit\s+Note\s+No\.?", line, re.I)),
                None
            )
            values = []
            if label_index is not None:
                for candidate_line in lines[label_index + 1:label_index + 18]:
                    match = re.fullmatch(r"\s*[:：]\s*(.*?)\s*", candidate_line)
                    if match and match.group(1):
                        values.append(match.group(1).strip())
                        if len(values) >= 5:
                            break

            credit_note_number = re.sub(r"[^A-Za-z0-9]", "", values[0]) if len(values) >= 1 else ""
            reference = re.sub(r"[^A-Za-z0-9]", "", values[3]) if len(values) >= 4 else ""
            registered_number = re.sub(r"[^A-Za-z0-9]", "", str(row.get("invoice_number") or ""))

            # Do not reclassify a different invoice merely because its TXT contains
            # credit-note wording. Require the extracted credit-note number to match.
            if not credit_note_number or not registered_number or credit_note_number != registered_number:
                continue

            updates = {}
            if str(row.get("document_type") or "").upper() != "TAX_CREDIT_NOTE":
                updates["document_type"] = "TAX_CREDIT_NOTE"
            if reference and len(reference) >= 6:
                updates["additional_reference_number"] = reference
            if not updates:
                continue

            conn.execute(
                """UPDATE public.AP_INVOICE_AUDIT_LOG
                   SET event_details=COALESCE(event_details,'{}'::jsonb) || %s::jsonb
                   WHERE invoice_id=%s
                     AND event_type='INVOICE_APPROVED_AND_SAVED'
                     AND created_at=(
                         SELECT MAX(a2.created_at)
                         FROM public.AP_INVOICE_AUDIT_LOG a2
                         WHERE a2.invoice_id=%s
                           AND a2.event_type='INVOICE_APPROVED_AND_SAVED'
                     )""",
                (json.dumps(updates), row["invoice_id"], row["invoice_id"]),
            )
            if "document_type" in updates:
                classified += 1
            if "additional_reference_number" in updates:
                references_recovered += 1
    return {
        "scanned": scanned,
        "classified_as_credit_note": classified,
        "references_recovered": references_recovered,
    }


def recover_missing_pending_credit_note_numbers() -> dict[str, int]:
    """Fill a missing pending credit-note number from its saved TXT only.

    This updates only AP_UPLOAD_INTAKE_QUEUE.extraction_result.fields for a pending
    intake. It never changes AP_INVOICE_SUMMARY, financial values, or invoice status.
    """
    scanned = 0
    recovered = 0
    with get_connection() as conn:
        rows = conn.execute(
            """SELECT intake_id, extracted_text, extraction_result
               FROM public.AP_UPLOAD_INTAKE_QUEUE
               WHERE processing_status NOT IN ('CLEARED','DELETED','COMPLETED')
                 AND extracted_text ILIKE '%TAX CREDIT NOTE%'
                 AND (
                     NULLIF(BTRIM(extraction_result->'fields'->>'invoice_number_candidate'),'') IS NULL
                     OR extraction_result->'fields'->>'invoice_number_candidate'='Invoice number pending'
                 )
               ORDER BY uploaded_at DESC"""
        ).fetchall()
        for row in rows:
            scanned += 1
            text_value = str(row.get("extracted_text") or "")
            lines = text_value.splitlines()
            credit_note_number = None
            for label_index, label_line in enumerate(lines):
                if re.fullmatch(r"\s*Tax\s+Credit\s+Note\s+No\.?\s*", label_line, re.I):
                    values = []
                    for value_line in lines[label_index + 1:label_index + 18]:
                        value_match = re.fullmatch(r"\s*[:：]\s*(.*?)\s*", value_line)
                        if value_match and value_match.group(1):
                            values.append(value_match.group(1).strip())
                            if len(values) >= 5:
                                break
                    if values:
                        candidate = re.sub(r"[^A-Za-z0-9]", "", values[0])
                        if candidate.isdigit() and len(candidate) >= 6:
                            credit_note_number = candidate
                    break
            if not credit_note_number:
                continue
            fields_patch = json.dumps({
                "invoice_number_candidate": credit_note_number,
                "document_type_candidate": "TAX_CREDIT_NOTE",
            })
            conn.execute(
                """UPDATE public.AP_UPLOAD_INTAKE_QUEUE
                   SET extraction_result=jsonb_set(
                       COALESCE(extraction_result,'{}'::jsonb),
                       '{fields}',
                       COALESCE(extraction_result->'fields','{}'::jsonb) || %s::jsonb,
                       TRUE
                   ),
                   updated_at=NOW()
                   WHERE intake_id=%s
                     AND processing_status NOT IN ('CLEARED','DELETED','COMPLETED')
                     AND (
                         NULLIF(BTRIM(extraction_result->'fields'->>'invoice_number_candidate'),'') IS NULL
                         OR extraction_result->'fields'->>'invoice_number_candidate'='Invoice number pending'
                     )""",
                (fields_patch, row["intake_id"]),
            )
            recovered += 1
    return {"scanned": scanned, "invoice_numbers_recovered": recovered}

                                  THEN (f->>'vat_amount_candidate')::numeric END,
                             0
                         )
                     ) AS total_amount,
                     q.uploaded_at::date AS record_date
                   FROM public.AP_UPLOAD_INTAKE_QUEUE q
                   CROSS JOIN LATERAL (SELECT COALESCE(q.extraction_result->'fields','{}'::jsonb) AS f) x
                   LEFT JOIN public.AP_INVOICE_TOTAL_AMT t ON t.intake_id=q.intake_id
                   LEFT JOIN (
                       SELECT intake_id, SUM(COALESCE(vat_amount,0)) AS vat_amount
                       FROM public.AP_INPUT_VAT GROUP BY intake_id
                   ) v ON v.intake_id=q.intake_id
                   WHERE q.processing_status='PENDING_REVIEW'
               ), filtered_pending AS (
                   SELECT * FROM pending_docs
                   WHERE (%s='all') OR
                         (%s='month' AND date_trunc('month',record_date)=date_trunc('month',CURRENT_DATE)) OR
                         (%s='quarter' AND date_trunc('quarter',record_date)=date_trunc('quarter',CURRENT_DATE)) OR
                         (%s='year' AND date_trunc('year',record_date)=date_trunc('year',CURRENT_DATE)) OR
                         (%s='custom' AND (%s::date IS NULL OR record_date >= %s::date)
                                        AND (%s::date IS NULL OR record_date <= %s::date))
               )
               SELECT
                 COALESCE(SUM(ABS(net_amount)) FILTER (WHERE document_type<>'TAX_CREDIT_NOTE'),0) AS pending_purchase_net,
                 COALESCE(SUM(ABS(vat_amount)) FILTER (WHERE document_type<>'TAX_CREDIT_NOTE'),0) AS pending_invoice_vat,
                 COALESCE(SUM(ABS(total_amount)) FILTER (WHERE document_type<>'TAX_CREDIT_NOTE'),0) AS pending_purchase_total,
                 COALESCE(SUM(ABS(net_amount)) FILTER (WHERE document_type='TAX_CREDIT_NOTE'),0) AS pending_return_net,
                 COALESCE(SUM(ABS(vat_amount)) FILTER (WHERE document_type='TAX_CREDIT_NOTE'),0) AS pending_return_vat,
                 COALESCE(SUM(ABS(total_amount)) FILTER (WHERE document_type='TAX_CREDIT_NOTE'),0) AS pending_return_total
               FROM filtered_pending""",
            (period, period, period, period, period,
             date_from, date_from, date_to, date_to),
        ).fetchone()

        # Include current pending-review OCR intake alongside approved AP invoices
        # in the VAT and Purchases-vs-Returns charts. This prevents a dashboard
        # containing only pending invoices from incorrectly displaying "No data".
        # Keep the two invoice states separately available to the dashboard.
        # invoice_vat is the approved/processed amount from AP_INVOICE_SUMMARY.
        values["approved_input_vat"] = float(values["invoice_vat"] or 0)
        values["pending_input_vat"] = float(pending_totals["pending_invoice_vat"] or 0)
        values["invoice_vat"] = values["approved_input_vat"] + values["pending_input_vat"]
        values["return_vat"] += float(pending_totals["pending_return_vat"] or 0)
        values["purchase_net"] += float(pending_totals["pending_purchase_net"] or 0)
        values["return_net"] += float(pending_totals["pending_return_net"] or 0)
        values["purchase_total"] += float(pending_totals["pending_purchase_total"] or 0)
        values["return_total"] += float(pending_totals["pending_return_total"] or 0)
        values["all_purchase_total"] = values["purchase_total"] + float(pending_totals["pending_purchase_total"] or 0)
        values["all_return_total"] = values["return_total"] + float(pending_totals["pending_return_total"] or 0)
        values["all_net_ap"] = values["all_purchase_total"] - values["all_return_total"]

        # Approval status is a current-state distribution, not an event count.
        # Undo Approval requeues the same intake as PENDING_REVIEW; DISTINCT ON
        # with priority prevents that invoice also being counted as REVERSED.
        status_rows = conn.execute(
            """WITH status_rows AS (
                   SELECT q.intake_id::text AS record_key, 'PENDING'::text AS status,
                          q.uploaded_at::date AS record_date, 1 AS priority
                   FROM public.AP_UPLOAD_INTAKE_QUEUE q
                   WHERE q.processing_status='PENDING_REVIEW'
                   UNION ALL
                   SELECT COALESCE(NULLIF(a.event_details->>'intake_id',''),s.invoice_id::text) AS record_key,
                          'APPROVED'::text AS status,
                          COALESCE(s.invoice_date,s.uploaded_at::date) AS record_date, 2 AS priority
                   FROM public.AP_INVOICE_SUMMARY s
                   LEFT JOIN LATERAL (
                       SELECT event_details FROM public.AP_INVOICE_AUDIT_LOG
                       WHERE invoice_id=s.invoice_id AND event_type='INVOICE_APPROVED_AND_SAVED'
                       ORDER BY created_at DESC LIMIT 1
                   ) a ON TRUE
                   WHERE s.approval_status='APPROVED'
                     AND COALESCE(s.deleted_flag,'N')<>'X'
                     AND NOT COALESCE(s.is_duplicate,FALSE)
                     AND NOT COALESCE(s.is_rejected,FALSE)
                     AND COALESCE(s.is_archived,FALSE)=FALSE
                   UNION ALL
                   SELECT COALESCE(NULLIF(r.event_details->>'intake_id',''),s.invoice_id::text) AS record_key,
                          'REVERSED'::text AS status,
                          COALESCE(s.invoice_date,s.uploaded_at::date) AS record_date, 3 AS priority
                   FROM public.AP_INVOICE_SUMMARY s
                   LEFT JOIN LATERAL (
                       SELECT event_details FROM public.AP_INVOICE_AUDIT_LOG
                       WHERE invoice_id=s.invoice_id AND event_type='APPROVAL_REVERSED'
                       ORDER BY created_at DESC LIMIT 1
                   ) r ON TRUE
                   WHERE s.approval_status='REVERSED'
                     AND NOT COALESCE(s.is_duplicate,FALSE)
                     AND NOT COALESCE(s.is_rejected,FALSE)
               ), current_status AS (
                   SELECT DISTINCT ON (record_key) record_key,status,record_date
                   FROM status_rows
                   ORDER BY record_key,priority
               ), filtered_status AS (
                   SELECT * FROM current_status
                   WHERE (%s='all') OR
                         (%s='month' AND date_trunc('month',record_date)=date_trunc('month',CURRENT_DATE)) OR
                         (%s='quarter' AND date_trunc('quarter',record_date)=date_trunc('quarter',CURRENT_DATE)) OR
                         (%s='year' AND date_trunc('year',record_date)=date_trunc('year',CURRENT_DATE)) OR
                         (%s='custom' AND (%s::date IS NULL OR record_date >= %s::date)
                                        AND (%s::date IS NULL OR record_date <= %s::date))
               )
               SELECT COUNT(*) FILTER (WHERE status='PENDING') AS pending,
                      COUNT(*) FILTER (WHERE status='APPROVED') AS approved,
                      COUNT(*) FILTER (WHERE status='REVERSED') AS reversed
               FROM filtered_status""",
            (period, period, period, period, period, date_from, date_from, date_to, date_to),
        ).fetchone()
        values["status_counts"] = {key: int(status_rows[key] or 0) for key in ("pending", "approved", "reversed")}

        # Build the monthly spend series inside the same selected window. The
        # bars show approved purchases less approved returns, by invoice date.
        monthly_rows = conn.execute(
            """WITH docs AS (
                   SELECT COALESCE(s.invoice_date,s.uploaded_at::date) AS record_date,
                          CASE WHEN COALESCE(a.event_details->>'document_type','TAX_INVOICE')='TAX_CREDIT_NOTE'
                                    THEN -CASE WHEN COALESCE(li.item_count,0)>0 THEN li.return_total
                                               ELSE ABS(COALESCE(s.total_amount,0)) END
                               ELSE COALESCE(s.total_amount,0) END AS net_total
                   FROM public.AP_INVOICE_SUMMARY s
                   LEFT JOIN LATERAL (
                        SELECT COUNT(*) AS item_count,
                               ABS(COALESCE(SUM(COALESCE(i.line_total,0)),0)) AS return_total
                        FROM public.AP_INVOICE_ITEMS i WHERE i.invoice_id=s.invoice_id
                    ) li ON TRUE
                    LEFT JOIN LATERAL (
                       SELECT event_details FROM public.AP_INVOICE_AUDIT_LOG
                       WHERE invoice_id=s.invoice_id AND event_type='INVOICE_APPROVED_AND_SAVED'
                       ORDER BY created_at DESC LIMIT 1
                    ) a ON TRUE
                   WHERE COALESCE(s.deleted_flag,'N')<>'X'
                     AND NOT COALESCE(s.is_duplicate,FALSE)
                     AND NOT COALESCE(s.is_rejected,FALSE)
                     AND COALESCE(s.is_archived,FALSE)=FALSE
                     AND COALESCE(s.is_verified,FALSE)=TRUE
                     AND s.processing_status='PROCESSED'
               ), bounds AS (
                   SELECT
                     CASE WHEN %s='month' THEN date_trunc('month',CURRENT_DATE)::date
                          WHEN %s='quarter' THEN date_trunc('quarter',CURRENT_DATE)::date
                          WHEN %s='year' THEN date_trunc('year',CURRENT_DATE)::date
                          WHEN %s='custom' THEN COALESCE(%s::date,MIN(record_date))
                          ELSE MIN(record_date) END AS start_date,
                     CASE WHEN %s='custom' THEN COALESCE(%s::date,CURRENT_DATE)
                          ELSE CURRENT_DATE END AS end_date
                   FROM docs
               ), months AS (
                   SELECT generate_series(
                       date_trunc('month',COALESCE(start_date,CURRENT_DATE)),
                       date_trunc('month',COALESCE(end_date,CURRENT_DATE)),
                       INTERVAL '1 month'
                   ) AS month_start
                   FROM bounds
                   WHERE COALESCE(start_date,CURRENT_DATE)<=COALESCE(end_date,CURRENT_DATE)
               ), monthly_docs AS (
                   SELECT date_trunc('month',d.record_date) AS month_start,
                          SUM(d.net_total) AS amount
                   FROM docs d CROSS JOIN bounds b
                   WHERE d.record_date>=COALESCE(b.start_date,CURRENT_DATE)
                     AND d.record_date<=COALESCE(b.end_date,CURRENT_DATE)
                   GROUP BY 1
               )
               SELECT to_char(m.month_start,'Mon YYYY') AS label,
                      COALESCE(d.amount,0) AS amount
               FROM months m LEFT JOIN monthly_docs d USING(month_start)
               ORDER BY m.month_start""",
            (period, period, period, period, date_from, period, date_to),
        ).fetchall()
        values["monthly_spend"] = [{"label": r["label"], "amount": float(r["amount"] or 0)} for r in monthly_rows]
        return values

def recover_missing_credit_note_references() -> dict[str, int]:
    """Recover credit-note classification/reference from the already-saved TXT.

    Only an explicit Tax Credit Note marker plus a matching credit-note number
    permits changing the audit classification. Financial rows are never updated.
    """
    scanned = 0
    classified = 0
    references_recovered = 0
    with get_connection() as conn:
        rows = conn.execute(
            """SELECT s.invoice_id, s.invoice_number,
                      latest.event_details->>'document_type' AS document_type,
                      q.extracted_text
               FROM public.AP_INVOICE_SUMMARY s
               JOIN LATERAL (
                   SELECT a.event_details
                   FROM public.AP_INVOICE_AUDIT_LOG a
                   WHERE a.invoice_id=s.invoice_id
                     AND a.event_type='INVOICE_APPROVED_AND_SAVED'
                   ORDER BY a.created_at DESC LIMIT 1
               ) latest ON TRUE
               JOIN public.AP_UPLOAD_INTAKE_QUEUE q
                 ON q.intake_id::text=latest.event_details->>'intake_id'
               WHERE COALESCE(s.deleted_flag,'N')<>'X'
                 AND q.extracted_text ILIKE '%CREDIT NOTE%'
                 AND (
                     COALESCE(latest.event_details->>'document_type','')<>'TAX_CREDIT_NOTE'
                     OR NULLIF(BTRIM(latest.event_details->>'additional_reference_number'),'') IS NULL
                 )
               ORDER BY s.uploaded_at DESC"""
        ).fetchall()
        for row in rows:
            scanned += 1
            text_value = str(row.get("extracted_text") or "")
            if not re.search(r"TAX\s+CREDIT\s+NOTE|CREDIT\s+NOTE|CREDIT\s+MEMO", text_value, re.I):
                continue

            # Carrefour's TXT layout lists labels first and their colon-prefixed
            # values afterward: credit note number, order date, credit note date,
            # original invoice reference, reason.
            lines = text_value.splitlines()
            label_index = next(
                (idx for idx, line in enumerate(lines)
                 if re.search(r"Tax\s+Credit\s+Note\s+No\.?", line, re.I)),
                None
            )
            values = []
            if label_index is not None:
                for candidate_line in lines[label_index + 1:label_index + 18]:
                    match = re.fullmatch(r"\s*[:：]\s*(.*?)\s*", candidate_line)
                    if match and match.group(1):
                        values.append(match.group(1).strip())
                        if len(values) >= 5:
                            break

            credit_note_number = re.sub(r"[^A-Za-z0-9]", "", values[0]) if len(values) >= 1 else ""
            reference = re.sub(r"[^A-Za-z0-9]", "", values[3]) if len(values) >= 4 else ""
            registered_number = re.sub(r"[^A-Za-z0-9]", "", str(row.get("invoice_number") or ""))

            # Do not reclassify a different invoice merely because its TXT contains
            # credit-note wording. Require the extracted credit-note number to match.
            if not credit_note_number or not registered_number or credit_note_number != registered_number:
                continue

            updates = {}
            if str(row.get("document_type") or "").upper() != "TAX_CREDIT_NOTE":
                updates["document_type"] = "TAX_CREDIT_NOTE"
            if reference and len(reference) >= 6:
                updates["additional_reference_number"] = reference
            if not updates:
                continue

            conn.execute(
                """UPDATE public.AP_INVOICE_AUDIT_LOG
                   SET event_details=COALESCE(event_details,'{}'::jsonb) || %s::jsonb
                   WHERE invoice_id=%s
                     AND event_type='INVOICE_APPROVED_AND_SAVED'
                     AND created_at=(
                         SELECT MAX(a2.created_at)
                         FROM public.AP_INVOICE_AUDIT_LOG a2
                         WHERE a2.invoice_id=%s
                           AND a2.event_type='INVOICE_APPROVED_AND_SAVED'
                     )""",
                (json.dumps(updates), row["invoice_id"], row["invoice_id"]),
            )
            if "document_type" in updates:
                classified += 1
            if "additional_reference_number" in updates:
                references_recovered += 1
    return {
        "scanned": scanned,
        "classified_as_credit_note": classified,
        "references_recovered": references_recovered,
    }


def recover_missing_pending_credit_note_numbers() -> dict[str, int]:
    """Fill a missing pending credit-note number from its saved TXT only.

    This updates only AP_UPLOAD_INTAKE_QUEUE.extraction_result.fields for a pending
    intake. It never changes AP_INVOICE_SUMMARY, financial values, or invoice status.
    """
    scanned = 0
    recovered = 0
    with get_connection() as conn:
        rows = conn.execute(
            """SELECT intake_id, extracted_text, extraction_result
               FROM public.AP_UPLOAD_INTAKE_QUEUE
               WHERE processing_status NOT IN ('CLEARED','DELETED','COMPLETED')
                 AND extracted_text ILIKE '%TAX CREDIT NOTE%'
                 AND (
                     NULLIF(BTRIM(extraction_result->'fields'->>'invoice_number_candidate'),'') IS NULL
                     OR extraction_result->'fields'->>'invoice_number_candidate'='Invoice number pending'
                 )
               ORDER BY uploaded_at DESC"""
        ).fetchall()
        for row in rows:
            scanned += 1
            text_value = str(row.get("extracted_text") or "")
            lines = text_value.splitlines()
            credit_note_number = None
            for label_index, label_line in enumerate(lines):
                if re.fullmatch(r"\s*Tax\s+Credit\s+Note\s+No\.?\s*", label_line, re.I):
                    values = []
                    for value_line in lines[label_index + 1:label_index + 18]:
                        value_match = re.fullmatch(r"\s*[:：]\s*(.*?)\s*", value_line)
                        if value_match and value_match.group(1):
                            values.append(value_match.group(1).strip())
                            if len(values) >= 5:
                                break
                    if values:
                        candidate = re.sub(r"[^A-Za-z0-9]", "", values[0])
                        if candidate.isdigit() and len(candidate) >= 6:
                            credit_note_number = candidate
                    break
            if not credit_note_number:
                continue
            fields_patch = json.dumps({
                "invoice_number_candidate": credit_note_number,
                "document_type_candidate": "TAX_CREDIT_NOTE",
            })
            conn.execute(
                """UPDATE public.AP_UPLOAD_INTAKE_QUEUE
                   SET extraction_result=jsonb_set(
                       COALESCE(extraction_result,'{}'::jsonb),
                       '{fields}',
                       COALESCE(extraction_result->'fields','{}'::jsonb) || %s::jsonb,
                       TRUE
                   ),
                   updated_at=NOW()
                   WHERE intake_id=%s
                     AND processing_status NOT IN ('CLEARED','DELETED','COMPLETED')
                     AND (
                         NULLIF(BTRIM(extraction_result->'fields'->>'invoice_number_candidate'),'') IS NULL
                         OR extraction_result->'fields'->>'invoice_number_candidate'='Invoice number pending'
                     )""",
                (fields_patch, row["intake_id"]),
            )
            recovered += 1
    return {"scanned": scanned, "invoice_numbers_recovered": recovered}

                              THEN (f->>'vat_amount_candidate')::numeric END,
                         0
                     ) AS vat_amount,
                     COALESCE(t.total_amount,
                         CASE WHEN COALESCE(f->>'total_amount_candidate','') ~ '^-?[0-9]+([.][0-9]+)?
                   FROM public.AP_UPLOAD_INTAKE_QUEUE q
                   CROSS JOIN LATERAL (SELECT COALESCE(q.extraction_result->'fields','{}'::jsonb) AS f) x
                   LEFT JOIN public.AP_INVOICE_TOTAL_AMT t ON t.intake_id=q.intake_id
                   LEFT JOIN (
                       SELECT intake_id, SUM(COALESCE(vat_amount,0)) AS vat_amount
                       FROM public.AP_INPUT_VAT GROUP BY intake_id
                   ) v ON v.intake_id=q.intake_id
                   WHERE q.processing_status='PENDING_REVIEW'
               ), filtered_pending AS (
                   SELECT * FROM pending_docs
                   WHERE (%s='all') OR
                         (%s='month' AND date_trunc('month',record_date)=date_trunc('month',CURRENT_DATE)) OR
                         (%s='quarter' AND date_trunc('quarter',record_date)=date_trunc('quarter',CURRENT_DATE)) OR
                         (%s='year' AND date_trunc('year',record_date)=date_trunc('year',CURRENT_DATE)) OR
                         (%s='custom' AND (%s::date IS NULL OR record_date >= %s::date)
                                        AND (%s::date IS NULL OR record_date <= %s::date))
               )
               SELECT
                 COALESCE(SUM(ABS(net_amount)) FILTER (WHERE document_type<>'TAX_CREDIT_NOTE'),0) AS pending_purchase_net,
                 COALESCE(SUM(ABS(vat_amount)) FILTER (WHERE document_type<>'TAX_CREDIT_NOTE'),0) AS pending_invoice_vat,
                 COALESCE(SUM(ABS(total_amount)) FILTER (WHERE document_type<>'TAX_CREDIT_NOTE'),0) AS pending_purchase_total,
                 COALESCE(SUM(ABS(net_amount)) FILTER (WHERE document_type='TAX_CREDIT_NOTE'),0) AS pending_return_net,
                 COALESCE(SUM(ABS(vat_amount)) FILTER (WHERE document_type='TAX_CREDIT_NOTE'),0) AS pending_return_vat,
                 COALESCE(SUM(ABS(total_amount)) FILTER (WHERE document_type='TAX_CREDIT_NOTE'),0) AS pending_return_total
               FROM filtered_pending""",
            (period, period, period, period, period,
             date_from, date_from, date_to, date_to),
        ).fetchone()

        # Include current pending-review OCR intake alongside approved AP invoices
        # in the VAT and Purchases-vs-Returns charts. This prevents a dashboard
        # containing only pending invoices from incorrectly displaying "No data".
        # Keep the two invoice states separately available to the dashboard.
        # invoice_vat is the approved/processed amount from AP_INVOICE_SUMMARY.
        values["approved_input_vat"] = float(values["invoice_vat"] or 0)
        values["pending_input_vat"] = float(pending_totals["pending_invoice_vat"] or 0)
        values["invoice_vat"] = values["approved_input_vat"] + values["pending_input_vat"]
        values["return_vat"] += float(pending_totals["pending_return_vat"] or 0)
        values["purchase_net"] += float(pending_totals["pending_purchase_net"] or 0)
        values["return_net"] += float(pending_totals["pending_return_net"] or 0)
        values["purchase_total"] += float(pending_totals["pending_purchase_total"] or 0)
        values["return_total"] += float(pending_totals["pending_return_total"] or 0)
        values["all_purchase_total"] = values["purchase_total"] + float(pending_totals["pending_purchase_total"] or 0)
        values["all_return_total"] = values["return_total"] + float(pending_totals["pending_return_total"] or 0)
        values["all_net_ap"] = values["all_purchase_total"] - values["all_return_total"]

        # Approval status is a current-state distribution, not an event count.
        # Undo Approval requeues the same intake as PENDING_REVIEW; DISTINCT ON
        # with priority prevents that invoice also being counted as REVERSED.
        status_rows = conn.execute(
            """WITH status_rows AS (
                   SELECT q.intake_id::text AS record_key, 'PENDING'::text AS status,
                          q.uploaded_at::date AS record_date, 1 AS priority
                   FROM public.AP_UPLOAD_INTAKE_QUEUE q
                   WHERE q.processing_status='PENDING_REVIEW'
                   UNION ALL
                   SELECT COALESCE(NULLIF(a.event_details->>'intake_id',''),s.invoice_id::text) AS record_key,
                          'APPROVED'::text AS status,
                          COALESCE(s.invoice_date,s.uploaded_at::date) AS record_date, 2 AS priority
                   FROM public.AP_INVOICE_SUMMARY s
                   LEFT JOIN LATERAL (
                       SELECT event_details FROM public.AP_INVOICE_AUDIT_LOG
                       WHERE invoice_id=s.invoice_id AND event_type='INVOICE_APPROVED_AND_SAVED'
                       ORDER BY created_at DESC LIMIT 1
                   ) a ON TRUE
                   WHERE s.approval_status='APPROVED'
                     AND COALESCE(s.deleted_flag,'N')<>'X'
                     AND NOT COALESCE(s.is_duplicate,FALSE)
                     AND NOT COALESCE(s.is_rejected,FALSE)
                     AND COALESCE(s.is_archived,FALSE)=FALSE
                   UNION ALL
                   SELECT COALESCE(NULLIF(r.event_details->>'intake_id',''),s.invoice_id::text) AS record_key,
                          'REVERSED'::text AS status,
                          COALESCE(s.invoice_date,s.uploaded_at::date) AS record_date, 3 AS priority
                   FROM public.AP_INVOICE_SUMMARY s
                   LEFT JOIN LATERAL (
                       SELECT event_details FROM public.AP_INVOICE_AUDIT_LOG
                       WHERE invoice_id=s.invoice_id AND event_type='APPROVAL_REVERSED'
                       ORDER BY created_at DESC LIMIT 1
                   ) r ON TRUE
                   WHERE s.approval_status='REVERSED'
                     AND NOT COALESCE(s.is_duplicate,FALSE)
                     AND NOT COALESCE(s.is_rejected,FALSE)
               ), current_status AS (
                   SELECT DISTINCT ON (record_key) record_key,status,record_date
                   FROM status_rows
                   ORDER BY record_key,priority
               ), filtered_status AS (
                   SELECT * FROM current_status
                   WHERE (%s='all') OR
                         (%s='month' AND date_trunc('month',record_date)=date_trunc('month',CURRENT_DATE)) OR
                         (%s='quarter' AND date_trunc('quarter',record_date)=date_trunc('quarter',CURRENT_DATE)) OR
                         (%s='year' AND date_trunc('year',record_date)=date_trunc('year',CURRENT_DATE)) OR
                         (%s='custom' AND (%s::date IS NULL OR record_date >= %s::date)
                                        AND (%s::date IS NULL OR record_date <= %s::date))
               )
               SELECT COUNT(*) FILTER (WHERE status='PENDING') AS pending,
                      COUNT(*) FILTER (WHERE status='APPROVED') AS approved,
                      COUNT(*) FILTER (WHERE status='REVERSED') AS reversed
               FROM filtered_status""",
            (period, period, period, period, period, date_from, date_from, date_to, date_to),
        ).fetchone()
        values["status_counts"] = {key: int(status_rows[key] or 0) for key in ("pending", "approved", "reversed")}

        # Build the monthly spend series inside the same selected window. The
        # bars show approved purchases less approved returns, by invoice date.
        monthly_rows = conn.execute(
            """WITH docs AS (
                   SELECT COALESCE(s.invoice_date,s.uploaded_at::date) AS record_date,
                          CASE WHEN COALESCE(a.event_details->>'document_type','TAX_INVOICE')='TAX_CREDIT_NOTE'
                                    THEN -CASE WHEN COALESCE(li.item_count,0)>0 THEN li.return_total
                                               ELSE ABS(COALESCE(s.total_amount,0)) END
                               ELSE COALESCE(s.total_amount,0) END AS net_total
                   FROM public.AP_INVOICE_SUMMARY s
                   LEFT JOIN LATERAL (
                        SELECT COUNT(*) AS item_count,
                               ABS(COALESCE(SUM(COALESCE(i.line_total,0)),0)) AS return_total
                        FROM public.AP_INVOICE_ITEMS i WHERE i.invoice_id=s.invoice_id
                    ) li ON TRUE
                    LEFT JOIN LATERAL (
                       SELECT event_details FROM public.AP_INVOICE_AUDIT_LOG
                       WHERE invoice_id=s.invoice_id AND event_type='INVOICE_APPROVED_AND_SAVED'
                       ORDER BY created_at DESC LIMIT 1
                    ) a ON TRUE
                   WHERE COALESCE(s.deleted_flag,'N')<>'X'
                     AND NOT COALESCE(s.is_duplicate,FALSE)
                     AND NOT COALESCE(s.is_rejected,FALSE)
                     AND COALESCE(s.is_archived,FALSE)=FALSE
                     AND COALESCE(s.is_verified,FALSE)=TRUE
                     AND s.processing_status='PROCESSED'
               ), bounds AS (
                   SELECT
                     CASE WHEN %s='month' THEN date_trunc('month',CURRENT_DATE)::date
                          WHEN %s='quarter' THEN date_trunc('quarter',CURRENT_DATE)::date
                          WHEN %s='year' THEN date_trunc('year',CURRENT_DATE)::date
                          WHEN %s='custom' THEN COALESCE(%s::date,MIN(record_date))
                          ELSE MIN(record_date) END AS start_date,
                     CASE WHEN %s='custom' THEN COALESCE(%s::date,CURRENT_DATE)
                          ELSE CURRENT_DATE END AS end_date
                   FROM docs
               ), months AS (
                   SELECT generate_series(
                       date_trunc('month',COALESCE(start_date,CURRENT_DATE)),
                       date_trunc('month',COALESCE(end_date,CURRENT_DATE)),
                       INTERVAL '1 month'
                   ) AS month_start
                   FROM bounds
                   WHERE COALESCE(start_date,CURRENT_DATE)<=COALESCE(end_date,CURRENT_DATE)
               ), monthly_docs AS (
                   SELECT date_trunc('month',d.record_date) AS month_start,
                          SUM(d.net_total) AS amount
                   FROM docs d CROSS JOIN bounds b
                   WHERE d.record_date>=COALESCE(b.start_date,CURRENT_DATE)
                     AND d.record_date<=COALESCE(b.end_date,CURRENT_DATE)
                   GROUP BY 1
               )
               SELECT to_char(m.month_start,'Mon YYYY') AS label,
                      COALESCE(d.amount,0) AS amount
               FROM months m LEFT JOIN monthly_docs d USING(month_start)
               ORDER BY m.month_start""",
            (period, period, period, period, date_from, period, date_to),
        ).fetchall()
        values["monthly_spend"] = [{"label": r["label"], "amount": float(r["amount"] or 0)} for r in monthly_rows]
        return values

def recover_missing_credit_note_references() -> dict[str, int]:
    """Recover credit-note classification/reference from the already-saved TXT.

    Only an explicit Tax Credit Note marker plus a matching credit-note number
    permits changing the audit classification. Financial rows are never updated.
    """
    scanned = 0
    classified = 0
    references_recovered = 0
    with get_connection() as conn:
        rows = conn.execute(
            """SELECT s.invoice_id, s.invoice_number,
                      latest.event_details->>'document_type' AS document_type,
                      q.extracted_text
               FROM public.AP_INVOICE_SUMMARY s
               JOIN LATERAL (
                   SELECT a.event_details
                   FROM public.AP_INVOICE_AUDIT_LOG a
                   WHERE a.invoice_id=s.invoice_id
                     AND a.event_type='INVOICE_APPROVED_AND_SAVED'
                   ORDER BY a.created_at DESC LIMIT 1
               ) latest ON TRUE
               JOIN public.AP_UPLOAD_INTAKE_QUEUE q
                 ON q.intake_id::text=latest.event_details->>'intake_id'
               WHERE COALESCE(s.deleted_flag,'N')<>'X'
                 AND q.extracted_text ILIKE '%CREDIT NOTE%'
                 AND (
                     COALESCE(latest.event_details->>'document_type','')<>'TAX_CREDIT_NOTE'
                     OR NULLIF(BTRIM(latest.event_details->>'additional_reference_number'),'') IS NULL
                 )
               ORDER BY s.uploaded_at DESC"""
        ).fetchall()
        for row in rows:
            scanned += 1
            text_value = str(row.get("extracted_text") or "")
            if not re.search(r"TAX\s+CREDIT\s+NOTE|CREDIT\s+NOTE|CREDIT\s+MEMO", text_value, re.I):
                continue

            # Carrefour's TXT layout lists labels first and their colon-prefixed
            # values afterward: credit note number, order date, credit note date,
            # original invoice reference, reason.
            lines = text_value.splitlines()
            label_index = next(
                (idx for idx, line in enumerate(lines)
                 if re.search(r"Tax\s+Credit\s+Note\s+No\.?", line, re.I)),
                None
            )
            values = []
            if label_index is not None:
                for candidate_line in lines[label_index + 1:label_index + 18]:
                    match = re.fullmatch(r"\s*[:：]\s*(.*?)\s*", candidate_line)
                    if match and match.group(1):
                        values.append(match.group(1).strip())
                        if len(values) >= 5:
                            break

            credit_note_number = re.sub(r"[^A-Za-z0-9]", "", values[0]) if len(values) >= 1 else ""
            reference = re.sub(r"[^A-Za-z0-9]", "", values[3]) if len(values) >= 4 else ""
            registered_number = re.sub(r"[^A-Za-z0-9]", "", str(row.get("invoice_number") or ""))

            # Do not reclassify a different invoice merely because its TXT contains
            # credit-note wording. Require the extracted credit-note number to match.
            if not credit_note_number or not registered_number or credit_note_number != registered_number:
                continue

            updates = {}
            if str(row.get("document_type") or "").upper() != "TAX_CREDIT_NOTE":
                updates["document_type"] = "TAX_CREDIT_NOTE"
            if reference and len(reference) >= 6:
                updates["additional_reference_number"] = reference
            if not updates:
                continue

            conn.execute(
                """UPDATE public.AP_INVOICE_AUDIT_LOG
                   SET event_details=COALESCE(event_details,'{}'::jsonb) || %s::jsonb
                   WHERE invoice_id=%s
                     AND event_type='INVOICE_APPROVED_AND_SAVED'
                     AND created_at=(
                         SELECT MAX(a2.created_at)
                         FROM public.AP_INVOICE_AUDIT_LOG a2
                         WHERE a2.invoice_id=%s
                           AND a2.event_type='INVOICE_APPROVED_AND_SAVED'
                     )""",
                (json.dumps(updates), row["invoice_id"], row["invoice_id"]),
            )
            if "document_type" in updates:
                classified += 1
            if "additional_reference_number" in updates:
                references_recovered += 1
    return {
        "scanned": scanned,
        "classified_as_credit_note": classified,
        "references_recovered": references_recovered,
    }


def recover_missing_pending_credit_note_numbers() -> dict[str, int]:
    """Fill a missing pending credit-note number from its saved TXT only.

    This updates only AP_UPLOAD_INTAKE_QUEUE.extraction_result.fields for a pending
    intake. It never changes AP_INVOICE_SUMMARY, financial values, or invoice status.
    """
    scanned = 0
    recovered = 0
    with get_connection() as conn:
        rows = conn.execute(
            """SELECT intake_id, extracted_text, extraction_result
               FROM public.AP_UPLOAD_INTAKE_QUEUE
               WHERE processing_status NOT IN ('CLEARED','DELETED','COMPLETED')
                 AND extracted_text ILIKE '%TAX CREDIT NOTE%'
                 AND (
                     NULLIF(BTRIM(extraction_result->'fields'->>'invoice_number_candidate'),'') IS NULL
                     OR extraction_result->'fields'->>'invoice_number_candidate'='Invoice number pending'
                 )
               ORDER BY uploaded_at DESC"""
        ).fetchall()
        for row in rows:
            scanned += 1
            text_value = str(row.get("extracted_text") or "")
            lines = text_value.splitlines()
            credit_note_number = None
            for label_index, label_line in enumerate(lines):
                if re.fullmatch(r"\s*Tax\s+Credit\s+Note\s+No\.?\s*", label_line, re.I):
                    values = []
                    for value_line in lines[label_index + 1:label_index + 18]:
                        value_match = re.fullmatch(r"\s*[:：]\s*(.*?)\s*", value_line)
                        if value_match and value_match.group(1):
                            values.append(value_match.group(1).strip())
                            if len(values) >= 5:
                                break
                    if values:
                        candidate = re.sub(r"[^A-Za-z0-9]", "", values[0])
                        if candidate.isdigit() and len(candidate) >= 6:
                            credit_note_number = candidate
                    break
            if not credit_note_number:
                continue
            fields_patch = json.dumps({
                "invoice_number_candidate": credit_note_number,
                "document_type_candidate": "TAX_CREDIT_NOTE",
            })
            conn.execute(
                """UPDATE public.AP_UPLOAD_INTAKE_QUEUE
                   SET extraction_result=jsonb_set(
                       COALESCE(extraction_result,'{}'::jsonb),
                       '{fields}',
                       COALESCE(extraction_result->'fields','{}'::jsonb) || %s::jsonb,
                       TRUE
                   ),
                   updated_at=NOW()
                   WHERE intake_id=%s
                     AND processing_status NOT IN ('CLEARED','DELETED','COMPLETED')
                     AND (
                         NULLIF(BTRIM(extraction_result->'fields'->>'invoice_number_candidate'),'') IS NULL
                         OR extraction_result->'fields'->>'invoice_number_candidate'='Invoice number pending'
                     )""",
                (fields_patch, row["intake_id"]),
            )
            recovered += 1
    return {"scanned": scanned, "invoice_numbers_recovered": recovered}

                              THEN (f->>'vat_amount_candidate')::numeric END,
                         0
                     ) AS vat_amount,
                     COALESCE(t.total_amount,
                         CASE WHEN COALESCE(f->>'total_amount_candidate','') ~ '^-?[0-9]+([.][0-9]+)?                     q.uploaded_at::date AS record_date
                   FROM public.AP_UPLOAD_INTAKE_QUEUE q
                   CROSS JOIN LATERAL (SELECT COALESCE(q.extraction_result->'fields','{}'::jsonb) AS f) x
                   LEFT JOIN public.AP_INVOICE_TOTAL_AMT t ON t.intake_id=q.intake_id
                   LEFT JOIN (
                       SELECT intake_id, SUM(COALESCE(vat_amount,0)) AS vat_amount
                       FROM public.AP_INPUT_VAT GROUP BY intake_id
                   ) v ON v.intake_id=q.intake_id
                   WHERE q.processing_status='PENDING_REVIEW'
               ), filtered_pending AS (
                   SELECT * FROM pending_docs
                   WHERE (%s='all') OR
                         (%s='month' AND date_trunc('month',record_date)=date_trunc('month',CURRENT_DATE)) OR
                         (%s='quarter' AND date_trunc('quarter',record_date)=date_trunc('quarter',CURRENT_DATE)) OR
                         (%s='year' AND date_trunc('year',record_date)=date_trunc('year',CURRENT_DATE)) OR
                         (%s='custom' AND (%s::date IS NULL OR record_date >= %s::date)
                                        AND (%s::date IS NULL OR record_date <= %s::date))
               )
               SELECT
                 COALESCE(SUM(ABS(net_amount)) FILTER (WHERE document_type<>'TAX_CREDIT_NOTE'),0) AS pending_purchase_net,
                 COALESCE(SUM(ABS(vat_amount)) FILTER (WHERE document_type<>'TAX_CREDIT_NOTE'),0) AS pending_invoice_vat,
                 COALESCE(SUM(ABS(total_amount)) FILTER (WHERE document_type<>'TAX_CREDIT_NOTE'),0) AS pending_purchase_total,
                 COALESCE(SUM(ABS(net_amount)) FILTER (WHERE document_type='TAX_CREDIT_NOTE'),0) AS pending_return_net,
                 COALESCE(SUM(ABS(vat_amount)) FILTER (WHERE document_type='TAX_CREDIT_NOTE'),0) AS pending_return_vat,
                 COALESCE(SUM(ABS(total_amount)) FILTER (WHERE document_type='TAX_CREDIT_NOTE'),0) AS pending_return_total
               FROM filtered_pending""",
            (period, period, period, period, period,
             date_from, date_from, date_to, date_to),
        ).fetchone()

        # Include current pending-review OCR intake alongside approved AP invoices
        # in the VAT and Purchases-vs-Returns charts. This prevents a dashboard
        # containing only pending invoices from incorrectly displaying "No data".
        # Keep the two invoice states separately available to the dashboard.
        # invoice_vat is the approved/processed amount from AP_INVOICE_SUMMARY.
        values["approved_input_vat"] = float(values["invoice_vat"] or 0)
        values["pending_input_vat"] = float(pending_totals["pending_invoice_vat"] or 0)
        values["invoice_vat"] = values["approved_input_vat"] + values["pending_input_vat"]
        values["return_vat"] += float(pending_totals["pending_return_vat"] or 0)
        values["purchase_net"] += float(pending_totals["pending_purchase_net"] or 0)
        values["return_net"] += float(pending_totals["pending_return_net"] or 0)
        values["purchase_total"] += float(pending_totals["pending_purchase_total"] or 0)
        values["return_total"] += float(pending_totals["pending_return_total"] or 0)
        values["all_purchase_total"] = values["purchase_total"] + float(pending_totals["pending_purchase_total"] or 0)
        values["all_return_total"] = values["return_total"] + float(pending_totals["pending_return_total"] or 0)
        values["all_net_ap"] = values["all_purchase_total"] - values["all_return_total"]

        # Approval status is a current-state distribution, not an event count.
        # Undo Approval requeues the same intake as PENDING_REVIEW; DISTINCT ON
        # with priority prevents that invoice also being counted as REVERSED.
        status_rows = conn.execute(
            """WITH status_rows AS (
                   SELECT q.intake_id::text AS record_key, 'PENDING'::text AS status,
                          q.uploaded_at::date AS record_date, 1 AS priority
                   FROM public.AP_UPLOAD_INTAKE_QUEUE q
                   WHERE q.processing_status='PENDING_REVIEW'
                   UNION ALL
                   SELECT COALESCE(NULLIF(a.event_details->>'intake_id',''),s.invoice_id::text) AS record_key,
                          'APPROVED'::text AS status,
                          COALESCE(s.invoice_date,s.uploaded_at::date) AS record_date, 2 AS priority
                   FROM public.AP_INVOICE_SUMMARY s
                   LEFT JOIN LATERAL (
                       SELECT event_details FROM public.AP_INVOICE_AUDIT_LOG
                       WHERE invoice_id=s.invoice_id AND event_type='INVOICE_APPROVED_AND_SAVED'
                       ORDER BY created_at DESC LIMIT 1
                   ) a ON TRUE
                   WHERE s.approval_status='APPROVED'
                     AND COALESCE(s.deleted_flag,'N')<>'X'
                     AND NOT COALESCE(s.is_duplicate,FALSE)
                     AND NOT COALESCE(s.is_rejected,FALSE)
                     AND COALESCE(s.is_archived,FALSE)=FALSE
                   UNION ALL
                   SELECT COALESCE(NULLIF(r.event_details->>'intake_id',''),s.invoice_id::text) AS record_key,
                          'REVERSED'::text AS status,
                          COALESCE(s.invoice_date,s.uploaded_at::date) AS record_date, 3 AS priority
                   FROM public.AP_INVOICE_SUMMARY s
                   LEFT JOIN LATERAL (
                       SELECT event_details FROM public.AP_INVOICE_AUDIT_LOG
                       WHERE invoice_id=s.invoice_id AND event_type='APPROVAL_REVERSED'
                       ORDER BY created_at DESC LIMIT 1
                   ) r ON TRUE
                   WHERE s.approval_status='REVERSED'
                     AND NOT COALESCE(s.is_duplicate,FALSE)
                     AND NOT COALESCE(s.is_rejected,FALSE)
               ), current_status AS (
                   SELECT DISTINCT ON (record_key) record_key,status,record_date
                   FROM status_rows
                   ORDER BY record_key,priority
               ), filtered_status AS (
                   SELECT * FROM current_status
                   WHERE (%s='all') OR
                         (%s='month' AND date_trunc('month',record_date)=date_trunc('month',CURRENT_DATE)) OR
                         (%s='quarter' AND date_trunc('quarter',record_date)=date_trunc('quarter',CURRENT_DATE)) OR
                         (%s='year' AND date_trunc('year',record_date)=date_trunc('year',CURRENT_DATE)) OR
                         (%s='custom' AND (%s::date IS NULL OR record_date >= %s::date)
                                        AND (%s::date IS NULL OR record_date <= %s::date))
               )
               SELECT COUNT(*) FILTER (WHERE status='PENDING') AS pending,
                      COUNT(*) FILTER (WHERE status='APPROVED') AS approved,
                      COUNT(*) FILTER (WHERE status='REVERSED') AS reversed
               FROM filtered_status""",
            (period, period, period, period, period, date_from, date_from, date_to, date_to),
        ).fetchone()
        values["status_counts"] = {key: int(status_rows[key] or 0) for key in ("pending", "approved", "reversed")}

        # Build the monthly spend series inside the same selected window. The
        # bars show approved purchases less approved returns, by invoice date.
        monthly_rows = conn.execute(
            """WITH docs AS (
                   SELECT COALESCE(s.invoice_date,s.uploaded_at::date) AS record_date,
                          CASE WHEN COALESCE(a.event_details->>'document_type','TAX_INVOICE')='TAX_CREDIT_NOTE'
                                    THEN -CASE WHEN COALESCE(li.item_count,0)>0 THEN li.return_total
                                               ELSE ABS(COALESCE(s.total_amount,0)) END
                               ELSE COALESCE(s.total_amount,0) END AS net_total
                   FROM public.AP_INVOICE_SUMMARY s
                   LEFT JOIN LATERAL (
                        SELECT COUNT(*) AS item_count,
                               ABS(COALESCE(SUM(COALESCE(i.line_total,0)),0)) AS return_total
                        FROM public.AP_INVOICE_ITEMS i WHERE i.invoice_id=s.invoice_id
                    ) li ON TRUE
                    LEFT JOIN LATERAL (
                       SELECT event_details FROM public.AP_INVOICE_AUDIT_LOG
                       WHERE invoice_id=s.invoice_id AND event_type='INVOICE_APPROVED_AND_SAVED'
                       ORDER BY created_at DESC LIMIT 1
                    ) a ON TRUE
                   WHERE COALESCE(s.deleted_flag,'N')<>'X'
                     AND NOT COALESCE(s.is_duplicate,FALSE)
                     AND NOT COALESCE(s.is_rejected,FALSE)
                     AND COALESCE(s.is_archived,FALSE)=FALSE
                     AND COALESCE(s.is_verified,FALSE)=TRUE
                     AND s.processing_status='PROCESSED'
               ), bounds AS (
                   SELECT
                     CASE WHEN %s='month' THEN date_trunc('month',CURRENT_DATE)::date
                          WHEN %s='quarter' THEN date_trunc('quarter',CURRENT_DATE)::date
                          WHEN %s='year' THEN date_trunc('year',CURRENT_DATE)::date
                          WHEN %s='custom' THEN COALESCE(%s::date,MIN(record_date))
                          ELSE MIN(record_date) END AS start_date,
                     CASE WHEN %s='custom' THEN COALESCE(%s::date,CURRENT_DATE)
                          ELSE CURRENT_DATE END AS end_date
                   FROM docs
               ), months AS (
                   SELECT generate_series(
                       date_trunc('month',COALESCE(start_date,CURRENT_DATE)),
                       date_trunc('month',COALESCE(end_date,CURRENT_DATE)),
                       INTERVAL '1 month'
                   ) AS month_start
                   FROM bounds
                   WHERE COALESCE(start_date,CURRENT_DATE)<=COALESCE(end_date,CURRENT_DATE)
               ), monthly_docs AS (
                   SELECT date_trunc('month',d.record_date) AS month_start,
                          SUM(d.net_total) AS amount
                   FROM docs d CROSS JOIN bounds b
                   WHERE d.record_date>=COALESCE(b.start_date,CURRENT_DATE)
                     AND d.record_date<=COALESCE(b.end_date,CURRENT_DATE)
                   GROUP BY 1
               )
               SELECT to_char(m.month_start,'Mon YYYY') AS label,
                      COALESCE(d.amount,0) AS amount
               FROM months m LEFT JOIN monthly_docs d USING(month_start)
               ORDER BY m.month_start""",
            (period, period, period, period, date_from, period, date_to),
        ).fetchall()
        values["monthly_spend"] = [{"label": r["label"], "amount": float(r["amount"] or 0)} for r in monthly_rows]
        return values

def recover_missing_credit_note_references() -> dict[str, int]:
    """Recover credit-note classification/reference from the already-saved TXT.

    Only an explicit Tax Credit Note marker plus a matching credit-note number
    permits changing the audit classification. Financial rows are never updated.
    """
    scanned = 0
    classified = 0
    references_recovered = 0
    with get_connection() as conn:
        rows = conn.execute(
            """SELECT s.invoice_id, s.invoice_number,
                      latest.event_details->>'document_type' AS document_type,
                      q.extracted_text
               FROM public.AP_INVOICE_SUMMARY s
               JOIN LATERAL (
                   SELECT a.event_details
                   FROM public.AP_INVOICE_AUDIT_LOG a
                   WHERE a.invoice_id=s.invoice_id
                     AND a.event_type='INVOICE_APPROVED_AND_SAVED'
                   ORDER BY a.created_at DESC LIMIT 1
               ) latest ON TRUE
               JOIN public.AP_UPLOAD_INTAKE_QUEUE q
                 ON q.intake_id::text=latest.event_details->>'intake_id'
               WHERE COALESCE(s.deleted_flag,'N')<>'X'
                 AND q.extracted_text ILIKE '%CREDIT NOTE%'
                 AND (
                     COALESCE(latest.event_details->>'document_type','')<>'TAX_CREDIT_NOTE'
                     OR NULLIF(BTRIM(latest.event_details->>'additional_reference_number'),'') IS NULL
                 )
               ORDER BY s.uploaded_at DESC"""
        ).fetchall()
        for row in rows:
            scanned += 1
            text_value = str(row.get("extracted_text") or "")
            if not re.search(r"TAX\s+CREDIT\s+NOTE|CREDIT\s+NOTE|CREDIT\s+MEMO", text_value, re.I):
                continue

            # Carrefour's TXT layout lists labels first and their colon-prefixed
            # values afterward: credit note number, order date, credit note date,
            # original invoice reference, reason.
            lines = text_value.splitlines()
            label_index = next(
                (idx for idx, line in enumerate(lines)
                 if re.search(r"Tax\s+Credit\s+Note\s+No\.?", line, re.I)),
                None
            )
            values = []
            if label_index is not None:
                for candidate_line in lines[label_index + 1:label_index + 18]:
                    match = re.fullmatch(r"\s*[:：]\s*(.*?)\s*", candidate_line)
                    if match and match.group(1):
                        values.append(match.group(1).strip())
                        if len(values) >= 5:
                            break

            credit_note_number = re.sub(r"[^A-Za-z0-9]", "", values[0]) if len(values) >= 1 else ""
            reference = re.sub(r"[^A-Za-z0-9]", "", values[3]) if len(values) >= 4 else ""
            registered_number = re.sub(r"[^A-Za-z0-9]", "", str(row.get("invoice_number") or ""))

            # Do not reclassify a different invoice merely because its TXT contains
            # credit-note wording. Require the extracted credit-note number to match.
            if not credit_note_number or not registered_number or credit_note_number != registered_number:
                continue

            updates = {}
            if str(row.get("document_type") or "").upper() != "TAX_CREDIT_NOTE":
                updates["document_type"] = "TAX_CREDIT_NOTE"
            if reference and len(reference) >= 6:
                updates["additional_reference_number"] = reference
            if not updates:
                continue

            conn.execute(
                """UPDATE public.AP_INVOICE_AUDIT_LOG
                   SET event_details=COALESCE(event_details,'{}'::jsonb) || %s::jsonb
                   WHERE invoice_id=%s
                     AND event_type='INVOICE_APPROVED_AND_SAVED'
                     AND created_at=(
                         SELECT MAX(a2.created_at)
                         FROM public.AP_INVOICE_AUDIT_LOG a2
                         WHERE a2.invoice_id=%s
                           AND a2.event_type='INVOICE_APPROVED_AND_SAVED'
                     )""",
                (json.dumps(updates), row["invoice_id"], row["invoice_id"]),
            )
            if "document_type" in updates:
                classified += 1
            if "additional_reference_number" in updates:
                references_recovered += 1
    return {
        "scanned": scanned,
        "classified_as_credit_note": classified,
        "references_recovered": references_recovered,
    }


def recover_missing_pending_credit_note_numbers() -> dict[str, int]:
    """Fill a missing pending credit-note number from its saved TXT only.

    This updates only AP_UPLOAD_INTAKE_QUEUE.extraction_result.fields for a pending
    intake. It never changes AP_INVOICE_SUMMARY, financial values, or invoice status.
    """
    scanned = 0
    recovered = 0
    with get_connection() as conn:
        rows = conn.execute(
            """SELECT intake_id, extracted_text, extraction_result
               FROM public.AP_UPLOAD_INTAKE_QUEUE
               WHERE processing_status NOT IN ('CLEARED','DELETED','COMPLETED')
                 AND extracted_text ILIKE '%TAX CREDIT NOTE%'
                 AND (
                     NULLIF(BTRIM(extraction_result->'fields'->>'invoice_number_candidate'),'') IS NULL
                     OR extraction_result->'fields'->>'invoice_number_candidate'='Invoice number pending'
                 )
               ORDER BY uploaded_at DESC"""
        ).fetchall()
        for row in rows:
            scanned += 1
            text_value = str(row.get("extracted_text") or "")
            lines = text_value.splitlines()
            credit_note_number = None
            for label_index, label_line in enumerate(lines):
                if re.fullmatch(r"\s*Tax\s+Credit\s+Note\s+No\.?\s*", label_line, re.I):
                    values = []
                    for value_line in lines[label_index + 1:label_index + 18]:
                        value_match = re.fullmatch(r"\s*[:：]\s*(.*?)\s*", value_line)
                        if value_match and value_match.group(1):
                            values.append(value_match.group(1).strip())
                            if len(values) >= 5:
                                break
                    if values:
                        candidate = re.sub(r"[^A-Za-z0-9]", "", values[0])
                        if candidate.isdigit() and len(candidate) >= 6:
                            credit_note_number = candidate
                    break
            if not credit_note_number:
                continue
            fields_patch = json.dumps({
                "invoice_number_candidate": credit_note_number,
                "document_type_candidate": "TAX_CREDIT_NOTE",
            })
            conn.execute(
                """UPDATE public.AP_UPLOAD_INTAKE_QUEUE
                   SET extraction_result=jsonb_set(
                       COALESCE(extraction_result,'{}'::jsonb),
                       '{fields}',
                       COALESCE(extraction_result->'fields','{}'::jsonb) || %s::jsonb,
                       TRUE
                   ),
                   updated_at=NOW()
                   WHERE intake_id=%s
                     AND processing_status NOT IN ('CLEARED','DELETED','COMPLETED')
                     AND (
                         NULLIF(BTRIM(extraction_result->'fields'->>'invoice_number_candidate'),'') IS NULL
                         OR extraction_result->'fields'->>'invoice_number_candidate'='Invoice number pending'
                     )""",
                (fields_patch, row["intake_id"]),
            )
            recovered += 1
    return {"scanned": scanned, "invoice_numbers_recovered": recovered}

                              THEN (f->>'total_amount_candidate')::numeric END,
                         COALESCE(t.net_amount,
                             CASE WHEN COALESCE(f->>'net_amount_candidate','') ~ '^-?[0-9]+([.][0-9]+)?                     q.uploaded_at::date AS record_date
                   FROM public.AP_UPLOAD_INTAKE_QUEUE q
                   CROSS JOIN LATERAL (SELECT COALESCE(q.extraction_result->'fields','{}'::jsonb) AS f) x
                   LEFT JOIN public.AP_INVOICE_TOTAL_AMT t ON t.intake_id=q.intake_id
                   LEFT JOIN (
                       SELECT intake_id, SUM(COALESCE(vat_amount,0)) AS vat_amount
                       FROM public.AP_INPUT_VAT GROUP BY intake_id
                   ) v ON v.intake_id=q.intake_id
                   WHERE q.processing_status='PENDING_REVIEW'
               ), filtered_pending AS (
                   SELECT * FROM pending_docs
                   WHERE (%s='all') OR
                         (%s='month' AND date_trunc('month',record_date)=date_trunc('month',CURRENT_DATE)) OR
                         (%s='quarter' AND date_trunc('quarter',record_date)=date_trunc('quarter',CURRENT_DATE)) OR
                         (%s='year' AND date_trunc('year',record_date)=date_trunc('year',CURRENT_DATE)) OR
                         (%s='custom' AND (%s::date IS NULL OR record_date >= %s::date)
                                        AND (%s::date IS NULL OR record_date <= %s::date))
               )
               SELECT
                 COALESCE(SUM(ABS(net_amount)) FILTER (WHERE document_type<>'TAX_CREDIT_NOTE'),0) AS pending_purchase_net,
                 COALESCE(SUM(ABS(vat_amount)) FILTER (WHERE document_type<>'TAX_CREDIT_NOTE'),0) AS pending_invoice_vat,
                 COALESCE(SUM(ABS(total_amount)) FILTER (WHERE document_type<>'TAX_CREDIT_NOTE'),0) AS pending_purchase_total,
                 COALESCE(SUM(ABS(net_amount)) FILTER (WHERE document_type='TAX_CREDIT_NOTE'),0) AS pending_return_net,
                 COALESCE(SUM(ABS(vat_amount)) FILTER (WHERE document_type='TAX_CREDIT_NOTE'),0) AS pending_return_vat,
                 COALESCE(SUM(ABS(total_amount)) FILTER (WHERE document_type='TAX_CREDIT_NOTE'),0) AS pending_return_total
               FROM filtered_pending""",
            (period, period, period, period, period,
             date_from, date_from, date_to, date_to),
        ).fetchone()

        # Include current pending-review OCR intake alongside approved AP invoices
        # in the VAT and Purchases-vs-Returns charts. This prevents a dashboard
        # containing only pending invoices from incorrectly displaying "No data".
        # Keep the two invoice states separately available to the dashboard.
        # invoice_vat is the approved/processed amount from AP_INVOICE_SUMMARY.
        values["approved_input_vat"] = float(values["invoice_vat"] or 0)
        values["pending_input_vat"] = float(pending_totals["pending_invoice_vat"] or 0)
        values["invoice_vat"] = values["approved_input_vat"] + values["pending_input_vat"]
        values["return_vat"] += float(pending_totals["pending_return_vat"] or 0)
        values["purchase_net"] += float(pending_totals["pending_purchase_net"] or 0)
        values["return_net"] += float(pending_totals["pending_return_net"] or 0)
        values["purchase_total"] += float(pending_totals["pending_purchase_total"] or 0)
        values["return_total"] += float(pending_totals["pending_return_total"] or 0)
        values["all_purchase_total"] = values["purchase_total"] + float(pending_totals["pending_purchase_total"] or 0)
        values["all_return_total"] = values["return_total"] + float(pending_totals["pending_return_total"] or 0)
        values["all_net_ap"] = values["all_purchase_total"] - values["all_return_total"]

        # Approval status is a current-state distribution, not an event count.
        # Undo Approval requeues the same intake as PENDING_REVIEW; DISTINCT ON
        # with priority prevents that invoice also being counted as REVERSED.
        status_rows = conn.execute(
            """WITH status_rows AS (
                   SELECT q.intake_id::text AS record_key, 'PENDING'::text AS status,
                          q.uploaded_at::date AS record_date, 1 AS priority
                   FROM public.AP_UPLOAD_INTAKE_QUEUE q
                   WHERE q.processing_status='PENDING_REVIEW'
                   UNION ALL
                   SELECT COALESCE(NULLIF(a.event_details->>'intake_id',''),s.invoice_id::text) AS record_key,
                          'APPROVED'::text AS status,
                          COALESCE(s.invoice_date,s.uploaded_at::date) AS record_date, 2 AS priority
                   FROM public.AP_INVOICE_SUMMARY s
                   LEFT JOIN LATERAL (
                       SELECT event_details FROM public.AP_INVOICE_AUDIT_LOG
                       WHERE invoice_id=s.invoice_id AND event_type='INVOICE_APPROVED_AND_SAVED'
                       ORDER BY created_at DESC LIMIT 1
                   ) a ON TRUE
                   WHERE s.approval_status='APPROVED'
                     AND COALESCE(s.deleted_flag,'N')<>'X'
                     AND NOT COALESCE(s.is_duplicate,FALSE)
                     AND NOT COALESCE(s.is_rejected,FALSE)
                     AND COALESCE(s.is_archived,FALSE)=FALSE
                   UNION ALL
                   SELECT COALESCE(NULLIF(r.event_details->>'intake_id',''),s.invoice_id::text) AS record_key,
                          'REVERSED'::text AS status,
                          COALESCE(s.invoice_date,s.uploaded_at::date) AS record_date, 3 AS priority
                   FROM public.AP_INVOICE_SUMMARY s
                   LEFT JOIN LATERAL (
                       SELECT event_details FROM public.AP_INVOICE_AUDIT_LOG
                       WHERE invoice_id=s.invoice_id AND event_type='APPROVAL_REVERSED'
                       ORDER BY created_at DESC LIMIT 1
                   ) r ON TRUE
                   WHERE s.approval_status='REVERSED'
                     AND NOT COALESCE(s.is_duplicate,FALSE)
                     AND NOT COALESCE(s.is_rejected,FALSE)
               ), current_status AS (
                   SELECT DISTINCT ON (record_key) record_key,status,record_date
                   FROM status_rows
                   ORDER BY record_key,priority
               ), filtered_status AS (
                   SELECT * FROM current_status
                   WHERE (%s='all') OR
                         (%s='month' AND date_trunc('month',record_date)=date_trunc('month',CURRENT_DATE)) OR
                         (%s='quarter' AND date_trunc('quarter',record_date)=date_trunc('quarter',CURRENT_DATE)) OR
                         (%s='year' AND date_trunc('year',record_date)=date_trunc('year',CURRENT_DATE)) OR
                         (%s='custom' AND (%s::date IS NULL OR record_date >= %s::date)
                                        AND (%s::date IS NULL OR record_date <= %s::date))
               )
               SELECT COUNT(*) FILTER (WHERE status='PENDING') AS pending,
                      COUNT(*) FILTER (WHERE status='APPROVED') AS approved,
                      COUNT(*) FILTER (WHERE status='REVERSED') AS reversed
               FROM filtered_status""",
            (period, period, period, period, period, date_from, date_from, date_to, date_to),
        ).fetchone()
        values["status_counts"] = {key: int(status_rows[key] or 0) for key in ("pending", "approved", "reversed")}

        # Build the monthly spend series inside the same selected window. The
        # bars show approved purchases less approved returns, by invoice date.
        monthly_rows = conn.execute(
            """WITH docs AS (
                   SELECT COALESCE(s.invoice_date,s.uploaded_at::date) AS record_date,
                          CASE WHEN COALESCE(a.event_details->>'document_type','TAX_INVOICE')='TAX_CREDIT_NOTE'
                                    THEN -CASE WHEN COALESCE(li.item_count,0)>0 THEN li.return_total
                                               ELSE ABS(COALESCE(s.total_amount,0)) END
                               ELSE COALESCE(s.total_amount,0) END AS net_total
                   FROM public.AP_INVOICE_SUMMARY s
                   LEFT JOIN LATERAL (
                        SELECT COUNT(*) AS item_count,
                               ABS(COALESCE(SUM(COALESCE(i.line_total,0)),0)) AS return_total
                        FROM public.AP_INVOICE_ITEMS i WHERE i.invoice_id=s.invoice_id
                    ) li ON TRUE
                    LEFT JOIN LATERAL (
                       SELECT event_details FROM public.AP_INVOICE_AUDIT_LOG
                       WHERE invoice_id=s.invoice_id AND event_type='INVOICE_APPROVED_AND_SAVED'
                       ORDER BY created_at DESC LIMIT 1
                    ) a ON TRUE
                   WHERE COALESCE(s.deleted_flag,'N')<>'X'
                     AND NOT COALESCE(s.is_duplicate,FALSE)
                     AND NOT COALESCE(s.is_rejected,FALSE)
                     AND COALESCE(s.is_archived,FALSE)=FALSE
                     AND COALESCE(s.is_verified,FALSE)=TRUE
                     AND s.processing_status='PROCESSED'
               ), bounds AS (
                   SELECT
                     CASE WHEN %s='month' THEN date_trunc('month',CURRENT_DATE)::date
                          WHEN %s='quarter' THEN date_trunc('quarter',CURRENT_DATE)::date
                          WHEN %s='year' THEN date_trunc('year',CURRENT_DATE)::date
                          WHEN %s='custom' THEN COALESCE(%s::date,MIN(record_date))
                          ELSE MIN(record_date) END AS start_date,
                     CASE WHEN %s='custom' THEN COALESCE(%s::date,CURRENT_DATE)
                          ELSE CURRENT_DATE END AS end_date
                   FROM docs
               ), months AS (
                   SELECT generate_series(
                       date_trunc('month',COALESCE(start_date,CURRENT_DATE)),
                       date_trunc('month',COALESCE(end_date,CURRENT_DATE)),
                       INTERVAL '1 month'
                   ) AS month_start
                   FROM bounds
                   WHERE COALESCE(start_date,CURRENT_DATE)<=COALESCE(end_date,CURRENT_DATE)
               ), monthly_docs AS (
                   SELECT date_trunc('month',d.record_date) AS month_start,
                          SUM(d.net_total) AS amount
                   FROM docs d CROSS JOIN bounds b
                   WHERE d.record_date>=COALESCE(b.start_date,CURRENT_DATE)
                     AND d.record_date<=COALESCE(b.end_date,CURRENT_DATE)
                   GROUP BY 1
               )
               SELECT to_char(m.month_start,'Mon YYYY') AS label,
                      COALESCE(d.amount,0) AS amount
               FROM months m LEFT JOIN monthly_docs d USING(month_start)
               ORDER BY m.month_start""",
            (period, period, period, period, date_from, period, date_to),
        ).fetchall()
        values["monthly_spend"] = [{"label": r["label"], "amount": float(r["amount"] or 0)} for r in monthly_rows]
        return values

def recover_missing_credit_note_references() -> dict[str, int]:
    """Recover credit-note classification/reference from the already-saved TXT.

    Only an explicit Tax Credit Note marker plus a matching credit-note number
    permits changing the audit classification. Financial rows are never updated.
    """
    scanned = 0
    classified = 0
    references_recovered = 0
    with get_connection() as conn:
        rows = conn.execute(
            """SELECT s.invoice_id, s.invoice_number,
                      latest.event_details->>'document_type' AS document_type,
                      q.extracted_text
               FROM public.AP_INVOICE_SUMMARY s
               JOIN LATERAL (
                   SELECT a.event_details
                   FROM public.AP_INVOICE_AUDIT_LOG a
                   WHERE a.invoice_id=s.invoice_id
                     AND a.event_type='INVOICE_APPROVED_AND_SAVED'
                   ORDER BY a.created_at DESC LIMIT 1
               ) latest ON TRUE
               JOIN public.AP_UPLOAD_INTAKE_QUEUE q
                 ON q.intake_id::text=latest.event_details->>'intake_id'
               WHERE COALESCE(s.deleted_flag,'N')<>'X'
                 AND q.extracted_text ILIKE '%CREDIT NOTE%'
                 AND (
                     COALESCE(latest.event_details->>'document_type','')<>'TAX_CREDIT_NOTE'
                     OR NULLIF(BTRIM(latest.event_details->>'additional_reference_number'),'') IS NULL
                 )
               ORDER BY s.uploaded_at DESC"""
        ).fetchall()
        for row in rows:
            scanned += 1
            text_value = str(row.get("extracted_text") or "")
            if not re.search(r"TAX\s+CREDIT\s+NOTE|CREDIT\s+NOTE|CREDIT\s+MEMO", text_value, re.I):
                continue

            # Carrefour's TXT layout lists labels first and their colon-prefixed
            # values afterward: credit note number, order date, credit note date,
            # original invoice reference, reason.
            lines = text_value.splitlines()
            label_index = next(
                (idx for idx, line in enumerate(lines)
                 if re.search(r"Tax\s+Credit\s+Note\s+No\.?", line, re.I)),
                None
            )
            values = []
            if label_index is not None:
                for candidate_line in lines[label_index + 1:label_index + 18]:
                    match = re.fullmatch(r"\s*[:：]\s*(.*?)\s*", candidate_line)
                    if match and match.group(1):
                        values.append(match.group(1).strip())
                        if len(values) >= 5:
                            break

            credit_note_number = re.sub(r"[^A-Za-z0-9]", "", values[0]) if len(values) >= 1 else ""
            reference = re.sub(r"[^A-Za-z0-9]", "", values[3]) if len(values) >= 4 else ""
            registered_number = re.sub(r"[^A-Za-z0-9]", "", str(row.get("invoice_number") or ""))

            # Do not reclassify a different invoice merely because its TXT contains
            # credit-note wording. Require the extracted credit-note number to match.
            if not credit_note_number or not registered_number or credit_note_number != registered_number:
                continue

            updates = {}
            if str(row.get("document_type") or "").upper() != "TAX_CREDIT_NOTE":
                updates["document_type"] = "TAX_CREDIT_NOTE"
            if reference and len(reference) >= 6:
                updates["additional_reference_number"] = reference
            if not updates:
                continue

            conn.execute(
                """UPDATE public.AP_INVOICE_AUDIT_LOG
                   SET event_details=COALESCE(event_details,'{}'::jsonb) || %s::jsonb
                   WHERE invoice_id=%s
                     AND event_type='INVOICE_APPROVED_AND_SAVED'
                     AND created_at=(
                         SELECT MAX(a2.created_at)
                         FROM public.AP_INVOICE_AUDIT_LOG a2
                         WHERE a2.invoice_id=%s
                           AND a2.event_type='INVOICE_APPROVED_AND_SAVED'
                     )""",
                (json.dumps(updates), row["invoice_id"], row["invoice_id"]),
            )
            if "document_type" in updates:
                classified += 1
            if "additional_reference_number" in updates:
                references_recovered += 1
    return {
        "scanned": scanned,
        "classified_as_credit_note": classified,
        "references_recovered": references_recovered,
    }


def recover_missing_pending_credit_note_numbers() -> dict[str, int]:
    """Fill a missing pending credit-note number from its saved TXT only.

    This updates only AP_UPLOAD_INTAKE_QUEUE.extraction_result.fields for a pending
    intake. It never changes AP_INVOICE_SUMMARY, financial values, or invoice status.
    """
    scanned = 0
    recovered = 0
    with get_connection() as conn:
        rows = conn.execute(
            """SELECT intake_id, extracted_text, extraction_result
               FROM public.AP_UPLOAD_INTAKE_QUEUE
               WHERE processing_status NOT IN ('CLEARED','DELETED','COMPLETED')
                 AND extracted_text ILIKE '%TAX CREDIT NOTE%'
                 AND (
                     NULLIF(BTRIM(extraction_result->'fields'->>'invoice_number_candidate'),'') IS NULL
                     OR extraction_result->'fields'->>'invoice_number_candidate'='Invoice number pending'
                 )
               ORDER BY uploaded_at DESC"""
        ).fetchall()
        for row in rows:
            scanned += 1
            text_value = str(row.get("extracted_text") or "")
            lines = text_value.splitlines()
            credit_note_number = None
            for label_index, label_line in enumerate(lines):
                if re.fullmatch(r"\s*Tax\s+Credit\s+Note\s+No\.?\s*", label_line, re.I):
                    values = []
                    for value_line in lines[label_index + 1:label_index + 18]:
                        value_match = re.fullmatch(r"\s*[:：]\s*(.*?)\s*", value_line)
                        if value_match and value_match.group(1):
                            values.append(value_match.group(1).strip())
                            if len(values) >= 5:
                                break
                    if values:
                        candidate = re.sub(r"[^A-Za-z0-9]", "", values[0])
                        if candidate.isdigit() and len(candidate) >= 6:
                            credit_note_number = candidate
                    break
            if not credit_note_number:
                continue
            fields_patch = json.dumps({
                "invoice_number_candidate": credit_note_number,
                "document_type_candidate": "TAX_CREDIT_NOTE",
            })
            conn.execute(
                """UPDATE public.AP_UPLOAD_INTAKE_QUEUE
                   SET extraction_result=jsonb_set(
                       COALESCE(extraction_result,'{}'::jsonb),
                       '{fields}',
                       COALESCE(extraction_result->'fields','{}'::jsonb) || %s::jsonb,
                       TRUE
                   ),
                   updated_at=NOW()
                   WHERE intake_id=%s
                     AND processing_status NOT IN ('CLEARED','DELETED','COMPLETED')
                     AND (
                         NULLIF(BTRIM(extraction_result->'fields'->>'invoice_number_candidate'),'') IS NULL
                         OR extraction_result->'fields'->>'invoice_number_candidate'='Invoice number pending'
                     )""",
                (fields_patch, row["intake_id"]),
            )
            recovered += 1
    return {"scanned": scanned, "invoice_numbers_recovered": recovered}

                                  THEN (f->>'net_amount_candidate')::numeric END,
                             0
                         ) + COALESCE(v.vat_amount,t.vat_amount,
                             CASE WHEN COALESCE(f->>'vat_amount_candidate','') ~ '^-?[0-9]+([.][0-9]+)?                     q.uploaded_at::date AS record_date
                   FROM public.AP_UPLOAD_INTAKE_QUEUE q
                   CROSS JOIN LATERAL (SELECT COALESCE(q.extraction_result->'fields','{}'::jsonb) AS f) x
                   LEFT JOIN public.AP_INVOICE_TOTAL_AMT t ON t.intake_id=q.intake_id
                   LEFT JOIN (
                       SELECT intake_id, SUM(COALESCE(vat_amount,0)) AS vat_amount
                       FROM public.AP_INPUT_VAT GROUP BY intake_id
                   ) v ON v.intake_id=q.intake_id
                   WHERE q.processing_status='PENDING_REVIEW'
               ), filtered_pending AS (
                   SELECT * FROM pending_docs
                   WHERE (%s='all') OR
                         (%s='month' AND date_trunc('month',record_date)=date_trunc('month',CURRENT_DATE)) OR
                         (%s='quarter' AND date_trunc('quarter',record_date)=date_trunc('quarter',CURRENT_DATE)) OR
                         (%s='year' AND date_trunc('year',record_date)=date_trunc('year',CURRENT_DATE)) OR
                         (%s='custom' AND (%s::date IS NULL OR record_date >= %s::date)
                                        AND (%s::date IS NULL OR record_date <= %s::date))
               )
               SELECT
                 COALESCE(SUM(ABS(net_amount)) FILTER (WHERE document_type<>'TAX_CREDIT_NOTE'),0) AS pending_purchase_net,
                 COALESCE(SUM(ABS(vat_amount)) FILTER (WHERE document_type<>'TAX_CREDIT_NOTE'),0) AS pending_invoice_vat,
                 COALESCE(SUM(ABS(total_amount)) FILTER (WHERE document_type<>'TAX_CREDIT_NOTE'),0) AS pending_purchase_total,
                 COALESCE(SUM(ABS(net_amount)) FILTER (WHERE document_type='TAX_CREDIT_NOTE'),0) AS pending_return_net,
                 COALESCE(SUM(ABS(vat_amount)) FILTER (WHERE document_type='TAX_CREDIT_NOTE'),0) AS pending_return_vat,
                 COALESCE(SUM(ABS(total_amount)) FILTER (WHERE document_type='TAX_CREDIT_NOTE'),0) AS pending_return_total
               FROM filtered_pending""",
            (period, period, period, period, period,
             date_from, date_from, date_to, date_to),
        ).fetchone()

        # Include current pending-review OCR intake alongside approved AP invoices
        # in the VAT and Purchases-vs-Returns charts. This prevents a dashboard
        # containing only pending invoices from incorrectly displaying "No data".
        # Keep the two invoice states separately available to the dashboard.
        # invoice_vat is the approved/processed amount from AP_INVOICE_SUMMARY.
        values["approved_input_vat"] = float(values["invoice_vat"] or 0)
        values["pending_input_vat"] = float(pending_totals["pending_invoice_vat"] or 0)
        values["invoice_vat"] = values["approved_input_vat"] + values["pending_input_vat"]
        values["return_vat"] += float(pending_totals["pending_return_vat"] or 0)
        values["purchase_net"] += float(pending_totals["pending_purchase_net"] or 0)
        values["return_net"] += float(pending_totals["pending_return_net"] or 0)
        values["purchase_total"] += float(pending_totals["pending_purchase_total"] or 0)
        values["return_total"] += float(pending_totals["pending_return_total"] or 0)
        values["all_purchase_total"] = values["purchase_total"] + float(pending_totals["pending_purchase_total"] or 0)
        values["all_return_total"] = values["return_total"] + float(pending_totals["pending_return_total"] or 0)
        values["all_net_ap"] = values["all_purchase_total"] - values["all_return_total"]

        # Approval status is a current-state distribution, not an event count.
        # Undo Approval requeues the same intake as PENDING_REVIEW; DISTINCT ON
        # with priority prevents that invoice also being counted as REVERSED.
        status_rows = conn.execute(
            """WITH status_rows AS (
                   SELECT q.intake_id::text AS record_key, 'PENDING'::text AS status,
                          q.uploaded_at::date AS record_date, 1 AS priority
                   FROM public.AP_UPLOAD_INTAKE_QUEUE q
                   WHERE q.processing_status='PENDING_REVIEW'
                   UNION ALL
                   SELECT COALESCE(NULLIF(a.event_details->>'intake_id',''),s.invoice_id::text) AS record_key,
                          'APPROVED'::text AS status,
                          COALESCE(s.invoice_date,s.uploaded_at::date) AS record_date, 2 AS priority
                   FROM public.AP_INVOICE_SUMMARY s
                   LEFT JOIN LATERAL (
                       SELECT event_details FROM public.AP_INVOICE_AUDIT_LOG
                       WHERE invoice_id=s.invoice_id AND event_type='INVOICE_APPROVED_AND_SAVED'
                       ORDER BY created_at DESC LIMIT 1
                   ) a ON TRUE
                   WHERE s.approval_status='APPROVED'
                     AND COALESCE(s.deleted_flag,'N')<>'X'
                     AND NOT COALESCE(s.is_duplicate,FALSE)
                     AND NOT COALESCE(s.is_rejected,FALSE)
                     AND COALESCE(s.is_archived,FALSE)=FALSE
                   UNION ALL
                   SELECT COALESCE(NULLIF(r.event_details->>'intake_id',''),s.invoice_id::text) AS record_key,
                          'REVERSED'::text AS status,
                          COALESCE(s.invoice_date,s.uploaded_at::date) AS record_date, 3 AS priority
                   FROM public.AP_INVOICE_SUMMARY s
                   LEFT JOIN LATERAL (
                       SELECT event_details FROM public.AP_INVOICE_AUDIT_LOG
                       WHERE invoice_id=s.invoice_id AND event_type='APPROVAL_REVERSED'
                       ORDER BY created_at DESC LIMIT 1
                   ) r ON TRUE
                   WHERE s.approval_status='REVERSED'
                     AND NOT COALESCE(s.is_duplicate,FALSE)
                     AND NOT COALESCE(s.is_rejected,FALSE)
               ), current_status AS (
                   SELECT DISTINCT ON (record_key) record_key,status,record_date
                   FROM status_rows
                   ORDER BY record_key,priority
               ), filtered_status AS (
                   SELECT * FROM current_status
                   WHERE (%s='all') OR
                         (%s='month' AND date_trunc('month',record_date)=date_trunc('month',CURRENT_DATE)) OR
                         (%s='quarter' AND date_trunc('quarter',record_date)=date_trunc('quarter',CURRENT_DATE)) OR
                         (%s='year' AND date_trunc('year',record_date)=date_trunc('year',CURRENT_DATE)) OR
                         (%s='custom' AND (%s::date IS NULL OR record_date >= %s::date)
                                        AND (%s::date IS NULL OR record_date <= %s::date))
               )
               SELECT COUNT(*) FILTER (WHERE status='PENDING') AS pending,
                      COUNT(*) FILTER (WHERE status='APPROVED') AS approved,
                      COUNT(*) FILTER (WHERE status='REVERSED') AS reversed
               FROM filtered_status""",
            (period, period, period, period, period, date_from, date_from, date_to, date_to),
        ).fetchone()
        values["status_counts"] = {key: int(status_rows[key] or 0) for key in ("pending", "approved", "reversed")}

        # Build the monthly spend series inside the same selected window. The
        # bars show approved purchases less approved returns, by invoice date.
        monthly_rows = conn.execute(
            """WITH docs AS (
                   SELECT COALESCE(s.invoice_date,s.uploaded_at::date) AS record_date,
                          CASE WHEN COALESCE(a.event_details->>'document_type','TAX_INVOICE')='TAX_CREDIT_NOTE'
                                    THEN -CASE WHEN COALESCE(li.item_count,0)>0 THEN li.return_total
                                               ELSE ABS(COALESCE(s.total_amount,0)) END
                               ELSE COALESCE(s.total_amount,0) END AS net_total
                   FROM public.AP_INVOICE_SUMMARY s
                   LEFT JOIN LATERAL (
                        SELECT COUNT(*) AS item_count,
                               ABS(COALESCE(SUM(COALESCE(i.line_total,0)),0)) AS return_total
                        FROM public.AP_INVOICE_ITEMS i WHERE i.invoice_id=s.invoice_id
                    ) li ON TRUE
                    LEFT JOIN LATERAL (
                       SELECT event_details FROM public.AP_INVOICE_AUDIT_LOG
                       WHERE invoice_id=s.invoice_id AND event_type='INVOICE_APPROVED_AND_SAVED'
                       ORDER BY created_at DESC LIMIT 1
                    ) a ON TRUE
                   WHERE COALESCE(s.deleted_flag,'N')<>'X'
                     AND NOT COALESCE(s.is_duplicate,FALSE)
                     AND NOT COALESCE(s.is_rejected,FALSE)
                     AND COALESCE(s.is_archived,FALSE)=FALSE
                     AND COALESCE(s.is_verified,FALSE)=TRUE
                     AND s.processing_status='PROCESSED'
               ), bounds AS (
                   SELECT
                     CASE WHEN %s='month' THEN date_trunc('month',CURRENT_DATE)::date
                          WHEN %s='quarter' THEN date_trunc('quarter',CURRENT_DATE)::date
                          WHEN %s='year' THEN date_trunc('year',CURRENT_DATE)::date
                          WHEN %s='custom' THEN COALESCE(%s::date,MIN(record_date))
                          ELSE MIN(record_date) END AS start_date,
                     CASE WHEN %s='custom' THEN COALESCE(%s::date,CURRENT_DATE)
                          ELSE CURRENT_DATE END AS end_date
                   FROM docs
               ), months AS (
                   SELECT generate_series(
                       date_trunc('month',COALESCE(start_date,CURRENT_DATE)),
                       date_trunc('month',COALESCE(end_date,CURRENT_DATE)),
                       INTERVAL '1 month'
                   ) AS month_start
                   FROM bounds
                   WHERE COALESCE(start_date,CURRENT_DATE)<=COALESCE(end_date,CURRENT_DATE)
               ), monthly_docs AS (
                   SELECT date_trunc('month',d.record_date) AS month_start,
                          SUM(d.net_total) AS amount
                   FROM docs d CROSS JOIN bounds b
                   WHERE d.record_date>=COALESCE(b.start_date,CURRENT_DATE)
                     AND d.record_date<=COALESCE(b.end_date,CURRENT_DATE)
                   GROUP BY 1
               )
               SELECT to_char(m.month_start,'Mon YYYY') AS label,
                      COALESCE(d.amount,0) AS amount
               FROM months m LEFT JOIN monthly_docs d USING(month_start)
               ORDER BY m.month_start""",
            (period, period, period, period, date_from, period, date_to),
        ).fetchall()
        values["monthly_spend"] = [{"label": r["label"], "amount": float(r["amount"] or 0)} for r in monthly_rows]
        return values

def recover_missing_credit_note_references() -> dict[str, int]:
    """Recover credit-note classification/reference from the already-saved TXT.

    Only an explicit Tax Credit Note marker plus a matching credit-note number
    permits changing the audit classification. Financial rows are never updated.
    """
    scanned = 0
    classified = 0
    references_recovered = 0
    with get_connection() as conn:
        rows = conn.execute(
            """SELECT s.invoice_id, s.invoice_number,
                      latest.event_details->>'document_type' AS document_type,
                      q.extracted_text
               FROM public.AP_INVOICE_SUMMARY s
               JOIN LATERAL (
                   SELECT a.event_details
                   FROM public.AP_INVOICE_AUDIT_LOG a
                   WHERE a.invoice_id=s.invoice_id
                     AND a.event_type='INVOICE_APPROVED_AND_SAVED'
                   ORDER BY a.created_at DESC LIMIT 1
               ) latest ON TRUE
               JOIN public.AP_UPLOAD_INTAKE_QUEUE q
                 ON q.intake_id::text=latest.event_details->>'intake_id'
               WHERE COALESCE(s.deleted_flag,'N')<>'X'
                 AND q.extracted_text ILIKE '%CREDIT NOTE%'
                 AND (
                     COALESCE(latest.event_details->>'document_type','')<>'TAX_CREDIT_NOTE'
                     OR NULLIF(BTRIM(latest.event_details->>'additional_reference_number'),'') IS NULL
                 )
               ORDER BY s.uploaded_at DESC"""
        ).fetchall()
        for row in rows:
            scanned += 1
            text_value = str(row.get("extracted_text") or "")
            if not re.search(r"TAX\s+CREDIT\s+NOTE|CREDIT\s+NOTE|CREDIT\s+MEMO", text_value, re.I):
                continue

            # Carrefour's TXT layout lists labels first and their colon-prefixed
            # values afterward: credit note number, order date, credit note date,
            # original invoice reference, reason.
            lines = text_value.splitlines()
            label_index = next(
                (idx for idx, line in enumerate(lines)
                 if re.search(r"Tax\s+Credit\s+Note\s+No\.?", line, re.I)),
                None
            )
            values = []
            if label_index is not None:
                for candidate_line in lines[label_index + 1:label_index + 18]:
                    match = re.fullmatch(r"\s*[:：]\s*(.*?)\s*", candidate_line)
                    if match and match.group(1):
                        values.append(match.group(1).strip())
                        if len(values) >= 5:
                            break

            credit_note_number = re.sub(r"[^A-Za-z0-9]", "", values[0]) if len(values) >= 1 else ""
            reference = re.sub(r"[^A-Za-z0-9]", "", values[3]) if len(values) >= 4 else ""
            registered_number = re.sub(r"[^A-Za-z0-9]", "", str(row.get("invoice_number") or ""))

            # Do not reclassify a different invoice merely because its TXT contains
            # credit-note wording. Require the extracted credit-note number to match.
            if not credit_note_number or not registered_number or credit_note_number != registered_number:
                continue

            updates = {}
            if str(row.get("document_type") or "").upper() != "TAX_CREDIT_NOTE":
                updates["document_type"] = "TAX_CREDIT_NOTE"
            if reference and len(reference) >= 6:
                updates["additional_reference_number"] = reference
            if not updates:
                continue

            conn.execute(
                """UPDATE public.AP_INVOICE_AUDIT_LOG
                   SET event_details=COALESCE(event_details,'{}'::jsonb) || %s::jsonb
                   WHERE invoice_id=%s
                     AND event_type='INVOICE_APPROVED_AND_SAVED'
                     AND created_at=(
                         SELECT MAX(a2.created_at)
                         FROM public.AP_INVOICE_AUDIT_LOG a2
                         WHERE a2.invoice_id=%s
                           AND a2.event_type='INVOICE_APPROVED_AND_SAVED'
                     )""",
                (json.dumps(updates), row["invoice_id"], row["invoice_id"]),
            )
            if "document_type" in updates:
                classified += 1
            if "additional_reference_number" in updates:
                references_recovered += 1
    return {
        "scanned": scanned,
        "classified_as_credit_note": classified,
        "references_recovered": references_recovered,
    }


def recover_missing_pending_credit_note_numbers() -> dict[str, int]:
    """Fill a missing pending credit-note number from its saved TXT only.

    This updates only AP_UPLOAD_INTAKE_QUEUE.extraction_result.fields for a pending
    intake. It never changes AP_INVOICE_SUMMARY, financial values, or invoice status.
    """
    scanned = 0
    recovered = 0
    with get_connection() as conn:
        rows = conn.execute(
            """SELECT intake_id, extracted_text, extraction_result
               FROM public.AP_UPLOAD_INTAKE_QUEUE
               WHERE processing_status NOT IN ('CLEARED','DELETED','COMPLETED')
                 AND extracted_text ILIKE '%TAX CREDIT NOTE%'
                 AND (
                     NULLIF(BTRIM(extraction_result->'fields'->>'invoice_number_candidate'),'') IS NULL
                     OR extraction_result->'fields'->>'invoice_number_candidate'='Invoice number pending'
                 )
               ORDER BY uploaded_at DESC"""
        ).fetchall()
        for row in rows:
            scanned += 1
            text_value = str(row.get("extracted_text") or "")
            lines = text_value.splitlines()
            credit_note_number = None
            for label_index, label_line in enumerate(lines):
                if re.fullmatch(r"\s*Tax\s+Credit\s+Note\s+No\.?\s*", label_line, re.I):
                    values = []
                    for value_line in lines[label_index + 1:label_index + 18]:
                        value_match = re.fullmatch(r"\s*[:：]\s*(.*?)\s*", value_line)
                        if value_match and value_match.group(1):
                            values.append(value_match.group(1).strip())
                            if len(values) >= 5:
                                break
                    if values:
                        candidate = re.sub(r"[^A-Za-z0-9]", "", values[0])
                        if candidate.isdigit() and len(candidate) >= 6:
                            credit_note_number = candidate
                    break
            if not credit_note_number:
                continue
            fields_patch = json.dumps({
                "invoice_number_candidate": credit_note_number,
                "document_type_candidate": "TAX_CREDIT_NOTE",
            })
            conn.execute(
                """UPDATE public.AP_UPLOAD_INTAKE_QUEUE
                   SET extraction_result=jsonb_set(
                       COALESCE(extraction_result,'{}'::jsonb),
                       '{fields}',
                       COALESCE(extraction_result->'fields','{}'::jsonb) || %s::jsonb,
                       TRUE
                   ),
                   updated_at=NOW()
                   WHERE intake_id=%s
                     AND processing_status NOT IN ('CLEARED','DELETED','COMPLETED')
                     AND (
                         NULLIF(BTRIM(extraction_result->'fields'->>'invoice_number_candidate'),'') IS NULL
                         OR extraction_result->'fields'->>'invoice_number_candidate'='Invoice number pending'
                     )""",
                (fields_patch, row["intake_id"]),
            )
            recovered += 1
    return {"scanned": scanned, "invoice_numbers_recovered": recovered}

                                  THEN (f->>'vat_amount_candidate')::numeric END,
                             0
                         )
                     ) AS total_amount,
                     q.uploaded_at::date AS record_date
                   FROM public.AP_UPLOAD_INTAKE_QUEUE q
                   CROSS JOIN LATERAL (SELECT COALESCE(q.extraction_result->'fields','{}'::jsonb) AS f) x
                   LEFT JOIN public.AP_INVOICE_TOTAL_AMT t ON t.intake_id=q.intake_id
                   LEFT JOIN (
                       SELECT intake_id, SUM(COALESCE(vat_amount,0)) AS vat_amount
                       FROM public.AP_INPUT_VAT GROUP BY intake_id
                   ) v ON v.intake_id=q.intake_id
                   WHERE q.processing_status='PENDING_REVIEW'
               ), filtered_pending AS (
                   SELECT * FROM pending_docs
                   WHERE (%s='all') OR
                         (%s='month' AND date_trunc('month',record_date)=date_trunc('month',CURRENT_DATE)) OR
                         (%s='quarter' AND date_trunc('quarter',record_date)=date_trunc('quarter',CURRENT_DATE)) OR
                         (%s='year' AND date_trunc('year',record_date)=date_trunc('year',CURRENT_DATE)) OR
                         (%s='custom' AND (%s::date IS NULL OR record_date >= %s::date)
                                        AND (%s::date IS NULL OR record_date <= %s::date))
               )
               SELECT
                 COALESCE(SUM(ABS(net_amount)) FILTER (WHERE document_type<>'TAX_CREDIT_NOTE'),0) AS pending_purchase_net,
                 COALESCE(SUM(ABS(vat_amount)) FILTER (WHERE document_type<>'TAX_CREDIT_NOTE'),0) AS pending_invoice_vat,
                 COALESCE(SUM(ABS(total_amount)) FILTER (WHERE document_type<>'TAX_CREDIT_NOTE'),0) AS pending_purchase_total,
                 COALESCE(SUM(ABS(net_amount)) FILTER (WHERE document_type='TAX_CREDIT_NOTE'),0) AS pending_return_net,
                 COALESCE(SUM(ABS(vat_amount)) FILTER (WHERE document_type='TAX_CREDIT_NOTE'),0) AS pending_return_vat,
                 COALESCE(SUM(ABS(total_amount)) FILTER (WHERE document_type='TAX_CREDIT_NOTE'),0) AS pending_return_total
               FROM filtered_pending""",
            (period, period, period, period, period,
             date_from, date_from, date_to, date_to),
        ).fetchone()

        # Include current pending-review OCR intake alongside approved AP invoices
        # in the VAT and Purchases-vs-Returns charts. This prevents a dashboard
        # containing only pending invoices from incorrectly displaying "No data".
        # Keep the two invoice states separately available to the dashboard.
        # invoice_vat is the approved/processed amount from AP_INVOICE_SUMMARY.
        values["approved_input_vat"] = float(values["invoice_vat"] or 0)
        values["pending_input_vat"] = float(pending_totals["pending_invoice_vat"] or 0)
        values["invoice_vat"] = values["approved_input_vat"] + values["pending_input_vat"]
        values["return_vat"] += float(pending_totals["pending_return_vat"] or 0)
        values["purchase_net"] += float(pending_totals["pending_purchase_net"] or 0)
        values["return_net"] += float(pending_totals["pending_return_net"] or 0)
        values["purchase_total"] += float(pending_totals["pending_purchase_total"] or 0)
        values["return_total"] += float(pending_totals["pending_return_total"] or 0)
        values["all_purchase_total"] = values["purchase_total"] + float(pending_totals["pending_purchase_total"] or 0)
        values["all_return_total"] = values["return_total"] + float(pending_totals["pending_return_total"] or 0)
        values["all_net_ap"] = values["all_purchase_total"] - values["all_return_total"]

        # Approval status is a current-state distribution, not an event count.
        # Undo Approval requeues the same intake as PENDING_REVIEW; DISTINCT ON
        # with priority prevents that invoice also being counted as REVERSED.
        status_rows = conn.execute(
            """WITH status_rows AS (
                   SELECT q.intake_id::text AS record_key, 'PENDING'::text AS status,
                          q.uploaded_at::date AS record_date, 1 AS priority
                   FROM public.AP_UPLOAD_INTAKE_QUEUE q
                   WHERE q.processing_status='PENDING_REVIEW'
                   UNION ALL
                   SELECT COALESCE(NULLIF(a.event_details->>'intake_id',''),s.invoice_id::text) AS record_key,
                          'APPROVED'::text AS status,
                          COALESCE(s.invoice_date,s.uploaded_at::date) AS record_date, 2 AS priority
                   FROM public.AP_INVOICE_SUMMARY s
                   LEFT JOIN LATERAL (
                       SELECT event_details FROM public.AP_INVOICE_AUDIT_LOG
                       WHERE invoice_id=s.invoice_id AND event_type='INVOICE_APPROVED_AND_SAVED'
                       ORDER BY created_at DESC LIMIT 1
                   ) a ON TRUE
                   WHERE s.approval_status='APPROVED'
                     AND COALESCE(s.deleted_flag,'N')<>'X'
                     AND NOT COALESCE(s.is_duplicate,FALSE)
                     AND NOT COALESCE(s.is_rejected,FALSE)
                     AND COALESCE(s.is_archived,FALSE)=FALSE
                   UNION ALL
                   SELECT COALESCE(NULLIF(r.event_details->>'intake_id',''),s.invoice_id::text) AS record_key,
                          'REVERSED'::text AS status,
                          COALESCE(s.invoice_date,s.uploaded_at::date) AS record_date, 3 AS priority
                   FROM public.AP_INVOICE_SUMMARY s
                   LEFT JOIN LATERAL (
                       SELECT event_details FROM public.AP_INVOICE_AUDIT_LOG
                       WHERE invoice_id=s.invoice_id AND event_type='APPROVAL_REVERSED'
                       ORDER BY created_at DESC LIMIT 1
                   ) r ON TRUE
                   WHERE s.approval_status='REVERSED'
                     AND NOT COALESCE(s.is_duplicate,FALSE)
                     AND NOT COALESCE(s.is_rejected,FALSE)
               ), current_status AS (
                   SELECT DISTINCT ON (record_key) record_key,status,record_date
                   FROM status_rows
                   ORDER BY record_key,priority
               ), filtered_status AS (
                   SELECT * FROM current_status
                   WHERE (%s='all') OR
                         (%s='month' AND date_trunc('month',record_date)=date_trunc('month',CURRENT_DATE)) OR
                         (%s='quarter' AND date_trunc('quarter',record_date)=date_trunc('quarter',CURRENT_DATE)) OR
                         (%s='year' AND date_trunc('year',record_date)=date_trunc('year',CURRENT_DATE)) OR
                         (%s='custom' AND (%s::date IS NULL OR record_date >= %s::date)
                                        AND (%s::date IS NULL OR record_date <= %s::date))
               )
               SELECT COUNT(*) FILTER (WHERE status='PENDING') AS pending,
                      COUNT(*) FILTER (WHERE status='APPROVED') AS approved,
                      COUNT(*) FILTER (WHERE status='REVERSED') AS reversed
               FROM filtered_status""",
            (period, period, period, period, period, date_from, date_from, date_to, date_to),
        ).fetchone()
        values["status_counts"] = {key: int(status_rows[key] or 0) for key in ("pending", "approved", "reversed")}

        # Build the monthly spend series inside the same selected window. The
        # bars show approved purchases less approved returns, by invoice date.
        monthly_rows = conn.execute(
            """WITH docs AS (
                   SELECT COALESCE(s.invoice_date,s.uploaded_at::date) AS record_date,
                          CASE WHEN COALESCE(a.event_details->>'document_type','TAX_INVOICE')='TAX_CREDIT_NOTE'
                                    THEN -CASE WHEN COALESCE(li.item_count,0)>0 THEN li.return_total
                                               ELSE ABS(COALESCE(s.total_amount,0)) END
                               ELSE COALESCE(s.total_amount,0) END AS net_total
                   FROM public.AP_INVOICE_SUMMARY s
                   LEFT JOIN LATERAL (
                        SELECT COUNT(*) AS item_count,
                               ABS(COALESCE(SUM(COALESCE(i.line_total,0)),0)) AS return_total
                        FROM public.AP_INVOICE_ITEMS i WHERE i.invoice_id=s.invoice_id
                    ) li ON TRUE
                    LEFT JOIN LATERAL (
                       SELECT event_details FROM public.AP_INVOICE_AUDIT_LOG
                       WHERE invoice_id=s.invoice_id AND event_type='INVOICE_APPROVED_AND_SAVED'
                       ORDER BY created_at DESC LIMIT 1
                    ) a ON TRUE
                   WHERE COALESCE(s.deleted_flag,'N')<>'X'
                     AND NOT COALESCE(s.is_duplicate,FALSE)
                     AND NOT COALESCE(s.is_rejected,FALSE)
                     AND COALESCE(s.is_archived,FALSE)=FALSE
                     AND COALESCE(s.is_verified,FALSE)=TRUE
                     AND s.processing_status='PROCESSED'
               ), bounds AS (
                   SELECT
                     CASE WHEN %s='month' THEN date_trunc('month',CURRENT_DATE)::date
                          WHEN %s='quarter' THEN date_trunc('quarter',CURRENT_DATE)::date
                          WHEN %s='year' THEN date_trunc('year',CURRENT_DATE)::date
                          WHEN %s='custom' THEN COALESCE(%s::date,MIN(record_date))
                          ELSE MIN(record_date) END AS start_date,
                     CASE WHEN %s='custom' THEN COALESCE(%s::date,CURRENT_DATE)
                          ELSE CURRENT_DATE END AS end_date
                   FROM docs
               ), months AS (
                   SELECT generate_series(
                       date_trunc('month',COALESCE(start_date,CURRENT_DATE)),
                       date_trunc('month',COALESCE(end_date,CURRENT_DATE)),
                       INTERVAL '1 month'
                   ) AS month_start
                   FROM bounds
                   WHERE COALESCE(start_date,CURRENT_DATE)<=COALESCE(end_date,CURRENT_DATE)
               ), monthly_docs AS (
                   SELECT date_trunc('month',d.record_date) AS month_start,
                          SUM(d.net_total) AS amount
                   FROM docs d CROSS JOIN bounds b
                   WHERE d.record_date>=COALESCE(b.start_date,CURRENT_DATE)
                     AND d.record_date<=COALESCE(b.end_date,CURRENT_DATE)
                   GROUP BY 1
               )
               SELECT to_char(m.month_start,'Mon YYYY') AS label,
                      COALESCE(d.amount,0) AS amount
               FROM months m LEFT JOIN monthly_docs d USING(month_start)
               ORDER BY m.month_start""",
            (period, period, period, period, date_from, period, date_to),
        ).fetchall()
        values["monthly_spend"] = [{"label": r["label"], "amount": float(r["amount"] or 0)} for r in monthly_rows]
        return values

def recover_missing_credit_note_references() -> dict[str, int]:
    """Recover credit-note classification/reference from the already-saved TXT.

    Only an explicit Tax Credit Note marker plus a matching credit-note number
    permits changing the audit classification. Financial rows are never updated.
    """
    scanned = 0
    classified = 0
    references_recovered = 0
    with get_connection() as conn:
        rows = conn.execute(
            """SELECT s.invoice_id, s.invoice_number,
                      latest.event_details->>'document_type' AS document_type,
                      q.extracted_text
               FROM public.AP_INVOICE_SUMMARY s
               JOIN LATERAL (
                   SELECT a.event_details
                   FROM public.AP_INVOICE_AUDIT_LOG a
                   WHERE a.invoice_id=s.invoice_id
                     AND a.event_type='INVOICE_APPROVED_AND_SAVED'
                   ORDER BY a.created_at DESC LIMIT 1
               ) latest ON TRUE
               JOIN public.AP_UPLOAD_INTAKE_QUEUE q
                 ON q.intake_id::text=latest.event_details->>'intake_id'
               WHERE COALESCE(s.deleted_flag,'N')<>'X'
                 AND q.extracted_text ILIKE '%CREDIT NOTE%'
                 AND (
                     COALESCE(latest.event_details->>'document_type','')<>'TAX_CREDIT_NOTE'
                     OR NULLIF(BTRIM(latest.event_details->>'additional_reference_number'),'') IS NULL
                 )
               ORDER BY s.uploaded_at DESC"""
        ).fetchall()
        for row in rows:
            scanned += 1
            text_value = str(row.get("extracted_text") or "")
            if not re.search(r"TAX\s+CREDIT\s+NOTE|CREDIT\s+NOTE|CREDIT\s+MEMO", text_value, re.I):
                continue

            # Carrefour's TXT layout lists labels first and their colon-prefixed
            # values afterward: credit note number, order date, credit note date,
            # original invoice reference, reason.
            lines = text_value.splitlines()
            label_index = next(
                (idx for idx, line in enumerate(lines)
                 if re.search(r"Tax\s+Credit\s+Note\s+No\.?", line, re.I)),
                None
            )
            values = []
            if label_index is not None:
                for candidate_line in lines[label_index + 1:label_index + 18]:
                    match = re.fullmatch(r"\s*[:：]\s*(.*?)\s*", candidate_line)
                    if match and match.group(1):
                        values.append(match.group(1).strip())
                        if len(values) >= 5:
                            break

            credit_note_number = re.sub(r"[^A-Za-z0-9]", "", values[0]) if len(values) >= 1 else ""
            reference = re.sub(r"[^A-Za-z0-9]", "", values[3]) if len(values) >= 4 else ""
            registered_number = re.sub(r"[^A-Za-z0-9]", "", str(row.get("invoice_number") or ""))

            # Do not reclassify a different invoice merely because its TXT contains
            # credit-note wording. Require the extracted credit-note number to match.
            if not credit_note_number or not registered_number or credit_note_number != registered_number:
                continue

            updates = {}
            if str(row.get("document_type") or "").upper() != "TAX_CREDIT_NOTE":
                updates["document_type"] = "TAX_CREDIT_NOTE"
            if reference and len(reference) >= 6:
                updates["additional_reference_number"] = reference
            if not updates:
                continue

            conn.execute(
                """UPDATE public.AP_INVOICE_AUDIT_LOG
                   SET event_details=COALESCE(event_details,'{}'::jsonb) || %s::jsonb
                   WHERE invoice_id=%s
                     AND event_type='INVOICE_APPROVED_AND_SAVED'
                     AND created_at=(
                         SELECT MAX(a2.created_at)
                         FROM public.AP_INVOICE_AUDIT_LOG a2
                         WHERE a2.invoice_id=%s
                           AND a2.event_type='INVOICE_APPROVED_AND_SAVED'
                     )""",
                (json.dumps(updates), row["invoice_id"], row["invoice_id"]),
            )
            if "document_type" in updates:
                classified += 1
            if "additional_reference_number" in updates:
                references_recovered += 1
    return {
        "scanned": scanned,
        "classified_as_credit_note": classified,
        "references_recovered": references_recovered,
    }


def recover_missing_pending_credit_note_numbers() -> dict[str, int]:
    """Fill a missing pending credit-note number from its saved TXT only.

    This updates only AP_UPLOAD_INTAKE_QUEUE.extraction_result.fields for a pending
    intake. It never changes AP_INVOICE_SUMMARY, financial values, or invoice status.
    """
    scanned = 0
    recovered = 0
    with get_connection() as conn:
        rows = conn.execute(
            """SELECT intake_id, extracted_text, extraction_result
               FROM public.AP_UPLOAD_INTAKE_QUEUE
               WHERE processing_status NOT IN ('CLEARED','DELETED','COMPLETED')
                 AND extracted_text ILIKE '%TAX CREDIT NOTE%'
                 AND (
                     NULLIF(BTRIM(extraction_result->'fields'->>'invoice_number_candidate'),'') IS NULL
                     OR extraction_result->'fields'->>'invoice_number_candidate'='Invoice number pending'
                 )
               ORDER BY uploaded_at DESC"""
        ).fetchall()
        for row in rows:
            scanned += 1
            text_value = str(row.get("extracted_text") or "")
            lines = text_value.splitlines()
            credit_note_number = None
            for label_index, label_line in enumerate(lines):
                if re.fullmatch(r"\s*Tax\s+Credit\s+Note\s+No\.?\s*", label_line, re.I):
                    values = []
                    for value_line in lines[label_index + 1:label_index + 18]:
                        value_match = re.fullmatch(r"\s*[:：]\s*(.*?)\s*", value_line)
                        if value_match and value_match.group(1):
                            values.append(value_match.group(1).strip())
                            if len(values) >= 5:
                                break
                    if values:
                        candidate = re.sub(r"[^A-Za-z0-9]", "", values[0])
                        if candidate.isdigit() and len(candidate) >= 6:
                            credit_note_number = candidate
                    break
            if not credit_note_number:
                continue
            fields_patch = json.dumps({
                "invoice_number_candidate": credit_note_number,
                "document_type_candidate": "TAX_CREDIT_NOTE",
            })
            conn.execute(
                """UPDATE public.AP_UPLOAD_INTAKE_QUEUE
                   SET extraction_result=jsonb_set(
                       COALESCE(extraction_result,'{}'::jsonb),
                       '{fields}',
                       COALESCE(extraction_result->'fields','{}'::jsonb) || %s::jsonb,
                       TRUE
                   ),
                   updated_at=NOW()
                   WHERE intake_id=%s
                     AND processing_status NOT IN ('CLEARED','DELETED','COMPLETED')
                     AND (
                         NULLIF(BTRIM(extraction_result->'fields'->>'invoice_number_candidate'),'') IS NULL
                         OR extraction_result->'fields'->>'invoice_number_candidate'='Invoice number pending'
                     )""",
                (fields_patch, row["intake_id"]),
            )
            recovered += 1
    return {"scanned": scanned, "invoice_numbers_recovered": recovered}

                              THEN (f->>'total_amount_candidate')::numeric END,
                         COALESCE(t.net_amount,0)+COALESCE(v.vat_amount,t.vat_amount,0)
                     ) AS total_amount,
                     q.uploaded_at::date AS record_date
                   FROM public.AP_UPLOAD_INTAKE_QUEUE q
                   CROSS JOIN LATERAL (SELECT COALESCE(q.extraction_result->'fields','{}'::jsonb) AS f) x
                   LEFT JOIN public.AP_INVOICE_TOTAL_AMT t ON t.intake_id=q.intake_id
                   LEFT JOIN (
                       SELECT intake_id, SUM(COALESCE(vat_amount,0)) AS vat_amount
                       FROM public.AP_INPUT_VAT GROUP BY intake_id
                   ) v ON v.intake_id=q.intake_id
                   WHERE q.processing_status='PENDING_REVIEW'
               ), filtered_pending AS (
                   SELECT * FROM pending_docs
                   WHERE (%s='all') OR
                         (%s='month' AND date_trunc('month',record_date)=date_trunc('month',CURRENT_DATE)) OR
                         (%s='quarter' AND date_trunc('quarter',record_date)=date_trunc('quarter',CURRENT_DATE)) OR
                         (%s='year' AND date_trunc('year',record_date)=date_trunc('year',CURRENT_DATE)) OR
                         (%s='custom' AND (%s::date IS NULL OR record_date >= %s::date)
                                        AND (%s::date IS NULL OR record_date <= %s::date))
               )
               SELECT
                 COALESCE(SUM(ABS(net_amount)) FILTER (WHERE document_type<>'TAX_CREDIT_NOTE'),0) AS pending_purchase_net,
                 COALESCE(SUM(ABS(vat_amount)) FILTER (WHERE document_type<>'TAX_CREDIT_NOTE'),0) AS pending_invoice_vat,
                 COALESCE(SUM(ABS(total_amount)) FILTER (WHERE document_type<>'TAX_CREDIT_NOTE'),0) AS pending_purchase_total,
                 COALESCE(SUM(ABS(net_amount)) FILTER (WHERE document_type='TAX_CREDIT_NOTE'),0) AS pending_return_net,
                 COALESCE(SUM(ABS(vat_amount)) FILTER (WHERE document_type='TAX_CREDIT_NOTE'),0) AS pending_return_vat,
                 COALESCE(SUM(ABS(total_amount)) FILTER (WHERE document_type='TAX_CREDIT_NOTE'),0) AS pending_return_total
               FROM filtered_pending""",
            (period, period, period, period, period,
             date_from, date_from, date_to, date_to),
        ).fetchone()

        # Include current pending-review OCR intake alongside approved AP invoices
        # in the VAT and Purchases-vs-Returns charts. This prevents a dashboard
        # containing only pending invoices from incorrectly displaying "No data".
        # Keep the two invoice states separately available to the dashboard.
        # invoice_vat is the approved/processed amount from AP_INVOICE_SUMMARY.
        values["approved_input_vat"] = float(values["invoice_vat"] or 0)
        values["pending_input_vat"] = float(pending_totals["pending_invoice_vat"] or 0)
        values["invoice_vat"] = values["approved_input_vat"] + values["pending_input_vat"]
        values["return_vat"] += float(pending_totals["pending_return_vat"] or 0)
        values["purchase_net"] += float(pending_totals["pending_purchase_net"] or 0)
        values["return_net"] += float(pending_totals["pending_return_net"] or 0)
        values["purchase_total"] += float(pending_totals["pending_purchase_total"] or 0)
        values["return_total"] += float(pending_totals["pending_return_total"] or 0)
        values["all_purchase_total"] = values["purchase_total"] + float(pending_totals["pending_purchase_total"] or 0)
        values["all_return_total"] = values["return_total"] + float(pending_totals["pending_return_total"] or 0)
        values["all_net_ap"] = values["all_purchase_total"] - values["all_return_total"]

        # Approval status is a current-state distribution, not an event count.
        # Undo Approval requeues the same intake as PENDING_REVIEW; DISTINCT ON
        # with priority prevents that invoice also being counted as REVERSED.
        status_rows = conn.execute(
            """WITH status_rows AS (
                   SELECT q.intake_id::text AS record_key, 'PENDING'::text AS status,
                          q.uploaded_at::date AS record_date, 1 AS priority
                   FROM public.AP_UPLOAD_INTAKE_QUEUE q
                   WHERE q.processing_status='PENDING_REVIEW'
                   UNION ALL
                   SELECT COALESCE(NULLIF(a.event_details->>'intake_id',''),s.invoice_id::text) AS record_key,
                          'APPROVED'::text AS status,
                          COALESCE(s.invoice_date,s.uploaded_at::date) AS record_date, 2 AS priority
                   FROM public.AP_INVOICE_SUMMARY s
                   LEFT JOIN LATERAL (
                       SELECT event_details FROM public.AP_INVOICE_AUDIT_LOG
                       WHERE invoice_id=s.invoice_id AND event_type='INVOICE_APPROVED_AND_SAVED'
                       ORDER BY created_at DESC LIMIT 1
                   ) a ON TRUE
                   WHERE s.approval_status='APPROVED'
                     AND COALESCE(s.deleted_flag,'N')<>'X'
                     AND NOT COALESCE(s.is_duplicate,FALSE)
                     AND NOT COALESCE(s.is_rejected,FALSE)
                     AND COALESCE(s.is_archived,FALSE)=FALSE
                   UNION ALL
                   SELECT COALESCE(NULLIF(r.event_details->>'intake_id',''),s.invoice_id::text) AS record_key,
                          'REVERSED'::text AS status,
                          COALESCE(s.invoice_date,s.uploaded_at::date) AS record_date, 3 AS priority
                   FROM public.AP_INVOICE_SUMMARY s
                   LEFT JOIN LATERAL (
                       SELECT event_details FROM public.AP_INVOICE_AUDIT_LOG
                       WHERE invoice_id=s.invoice_id AND event_type='APPROVAL_REVERSED'
                       ORDER BY created_at DESC LIMIT 1
                   ) r ON TRUE
                   WHERE s.approval_status='REVERSED'
                     AND NOT COALESCE(s.is_duplicate,FALSE)
                     AND NOT COALESCE(s.is_rejected,FALSE)
               ), current_status AS (
                   SELECT DISTINCT ON (record_key) record_key,status,record_date
                   FROM status_rows
                   ORDER BY record_key,priority
               ), filtered_status AS (
                   SELECT * FROM current_status
                   WHERE (%s='all') OR
                         (%s='month' AND date_trunc('month',record_date)=date_trunc('month',CURRENT_DATE)) OR
                         (%s='quarter' AND date_trunc('quarter',record_date)=date_trunc('quarter',CURRENT_DATE)) OR
                         (%s='year' AND date_trunc('year',record_date)=date_trunc('year',CURRENT_DATE)) OR
                         (%s='custom' AND (%s::date IS NULL OR record_date >= %s::date)
                                        AND (%s::date IS NULL OR record_date <= %s::date))
               )
               SELECT COUNT(*) FILTER (WHERE status='PENDING') AS pending,
                      COUNT(*) FILTER (WHERE status='APPROVED') AS approved,
                      COUNT(*) FILTER (WHERE status='REVERSED') AS reversed
               FROM filtered_status""",
            (period, period, period, period, period, date_from, date_from, date_to, date_to),
        ).fetchone()
        values["status_counts"] = {key: int(status_rows[key] or 0) for key in ("pending", "approved", "reversed")}

        # Build the monthly spend series inside the same selected window. The
        # bars show approved purchases less approved returns, by invoice date.
        monthly_rows = conn.execute(
            """WITH docs AS (
                   SELECT COALESCE(s.invoice_date,s.uploaded_at::date) AS record_date,
                          CASE WHEN COALESCE(a.event_details->>'document_type','TAX_INVOICE')='TAX_CREDIT_NOTE'
                                    THEN -CASE WHEN COALESCE(li.item_count,0)>0 THEN li.return_total
                                               ELSE ABS(COALESCE(s.total_amount,0)) END
                               ELSE COALESCE(s.total_amount,0) END AS net_total
                   FROM public.AP_INVOICE_SUMMARY s
                   LEFT JOIN LATERAL (
                        SELECT COUNT(*) AS item_count,
                               ABS(COALESCE(SUM(COALESCE(i.line_total,0)),0)) AS return_total
                        FROM public.AP_INVOICE_ITEMS i WHERE i.invoice_id=s.invoice_id
                    ) li ON TRUE
                    LEFT JOIN LATERAL (
                       SELECT event_details FROM public.AP_INVOICE_AUDIT_LOG
                       WHERE invoice_id=s.invoice_id AND event_type='INVOICE_APPROVED_AND_SAVED'
                       ORDER BY created_at DESC LIMIT 1
                    ) a ON TRUE
                   WHERE COALESCE(s.deleted_flag,'N')<>'X'
                     AND NOT COALESCE(s.is_duplicate,FALSE)
                     AND NOT COALESCE(s.is_rejected,FALSE)
                     AND COALESCE(s.is_archived,FALSE)=FALSE
                     AND COALESCE(s.is_verified,FALSE)=TRUE
                     AND s.processing_status='PROCESSED'
               ), bounds AS (
                   SELECT
                     CASE WHEN %s='month' THEN date_trunc('month',CURRENT_DATE)::date
                          WHEN %s='quarter' THEN date_trunc('quarter',CURRENT_DATE)::date
                          WHEN %s='year' THEN date_trunc('year',CURRENT_DATE)::date
                          WHEN %s='custom' THEN COALESCE(%s::date,MIN(record_date))
                          ELSE MIN(record_date) END AS start_date,
                     CASE WHEN %s='custom' THEN COALESCE(%s::date,CURRENT_DATE)
                          ELSE CURRENT_DATE END AS end_date
                   FROM docs
               ), months AS (
                   SELECT generate_series(
                       date_trunc('month',COALESCE(start_date,CURRENT_DATE)),
                       date_trunc('month',COALESCE(end_date,CURRENT_DATE)),
                       INTERVAL '1 month'
                   ) AS month_start
                   FROM bounds
                   WHERE COALESCE(start_date,CURRENT_DATE)<=COALESCE(end_date,CURRENT_DATE)
               ), monthly_docs AS (
                   SELECT date_trunc('month',d.record_date) AS month_start,
                          SUM(d.net_total) AS amount
                   FROM docs d CROSS JOIN bounds b
                   WHERE d.record_date>=COALESCE(b.start_date,CURRENT_DATE)
                     AND d.record_date<=COALESCE(b.end_date,CURRENT_DATE)
                   GROUP BY 1
               )
               SELECT to_char(m.month_start,'Mon YYYY') AS label,
                      COALESCE(d.amount,0) AS amount
               FROM months m LEFT JOIN monthly_docs d USING(month_start)
               ORDER BY m.month_start""",
            (period, period, period, period, date_from, period, date_to),
        ).fetchall()
        values["monthly_spend"] = [{"label": r["label"], "amount": float(r["amount"] or 0)} for r in monthly_rows]
        return values

def recover_missing_credit_note_references() -> dict[str, int]:
    """Recover credit-note classification/reference from the already-saved TXT.

    Only an explicit Tax Credit Note marker plus a matching credit-note number
    permits changing the audit classification. Financial rows are never updated.
    """
    scanned = 0
    classified = 0
    references_recovered = 0
    with get_connection() as conn:
        rows = conn.execute(
            """SELECT s.invoice_id, s.invoice_number,
                      latest.event_details->>'document_type' AS document_type,
                      q.extracted_text
               FROM public.AP_INVOICE_SUMMARY s
               JOIN LATERAL (
                   SELECT a.event_details
                   FROM public.AP_INVOICE_AUDIT_LOG a
                   WHERE a.invoice_id=s.invoice_id
                     AND a.event_type='INVOICE_APPROVED_AND_SAVED'
                   ORDER BY a.created_at DESC LIMIT 1
               ) latest ON TRUE
               JOIN public.AP_UPLOAD_INTAKE_QUEUE q
                 ON q.intake_id::text=latest.event_details->>'intake_id'
               WHERE COALESCE(s.deleted_flag,'N')<>'X'
                 AND q.extracted_text ILIKE '%CREDIT NOTE%'
                 AND (
                     COALESCE(latest.event_details->>'document_type','')<>'TAX_CREDIT_NOTE'
                     OR NULLIF(BTRIM(latest.event_details->>'additional_reference_number'),'') IS NULL
                 )
               ORDER BY s.uploaded_at DESC"""
        ).fetchall()
        for row in rows:
            scanned += 1
            text_value = str(row.get("extracted_text") or "")
            if not re.search(r"TAX\s+CREDIT\s+NOTE|CREDIT\s+NOTE|CREDIT\s+MEMO", text_value, re.I):
                continue

            # Carrefour's TXT layout lists labels first and their colon-prefixed
            # values afterward: credit note number, order date, credit note date,
            # original invoice reference, reason.
            lines = text_value.splitlines()
            label_index = next(
                (idx for idx, line in enumerate(lines)
                 if re.search(r"Tax\s+Credit\s+Note\s+No\.?", line, re.I)),
                None
            )
            values = []
            if label_index is not None:
                for candidate_line in lines[label_index + 1:label_index + 18]:
                    match = re.fullmatch(r"\s*[:：]\s*(.*?)\s*", candidate_line)
                    if match and match.group(1):
                        values.append(match.group(1).strip())
                        if len(values) >= 5:
                            break

            credit_note_number = re.sub(r"[^A-Za-z0-9]", "", values[0]) if len(values) >= 1 else ""
            reference = re.sub(r"[^A-Za-z0-9]", "", values[3]) if len(values) >= 4 else ""
            registered_number = re.sub(r"[^A-Za-z0-9]", "", str(row.get("invoice_number") or ""))

            # Do not reclassify a different invoice merely because its TXT contains
            # credit-note wording. Require the extracted credit-note number to match.
            if not credit_note_number or not registered_number or credit_note_number != registered_number:
                continue

            updates = {}
            if str(row.get("document_type") or "").upper() != "TAX_CREDIT_NOTE":
                updates["document_type"] = "TAX_CREDIT_NOTE"
            if reference and len(reference) >= 6:
                updates["additional_reference_number"] = reference
            if not updates:
                continue

            conn.execute(
                """UPDATE public.AP_INVOICE_AUDIT_LOG
                   SET event_details=COALESCE(event_details,'{}'::jsonb) || %s::jsonb
                   WHERE invoice_id=%s
                     AND event_type='INVOICE_APPROVED_AND_SAVED'
                     AND created_at=(
                         SELECT MAX(a2.created_at)
                         FROM public.AP_INVOICE_AUDIT_LOG a2
                         WHERE a2.invoice_id=%s
                           AND a2.event_type='INVOICE_APPROVED_AND_SAVED'
                     )""",
                (json.dumps(updates), row["invoice_id"], row["invoice_id"]),
            )
            if "document_type" in updates:
                classified += 1
            if "additional_reference_number" in updates:
                references_recovered += 1
    return {
        "scanned": scanned,
        "classified_as_credit_note": classified,
        "references_recovered": references_recovered,
    }


def recover_missing_pending_credit_note_numbers() -> dict[str, int]:
    """Fill a missing pending credit-note number from its saved TXT only.

    This updates only AP_UPLOAD_INTAKE_QUEUE.extraction_result.fields for a pending
    intake. It never changes AP_INVOICE_SUMMARY, financial values, or invoice status.
    """
    scanned = 0
    recovered = 0
    with get_connection() as conn:
        rows = conn.execute(
            """SELECT intake_id, extracted_text, extraction_result
               FROM public.AP_UPLOAD_INTAKE_QUEUE
               WHERE processing_status NOT IN ('CLEARED','DELETED','COMPLETED')
                 AND extracted_text ILIKE '%TAX CREDIT NOTE%'
                 AND (
                     NULLIF(BTRIM(extraction_result->'fields'->>'invoice_number_candidate'),'') IS NULL
                     OR extraction_result->'fields'->>'invoice_number_candidate'='Invoice number pending'
                 )
               ORDER BY uploaded_at DESC"""
        ).fetchall()
        for row in rows:
            scanned += 1
            text_value = str(row.get("extracted_text") or "")
            lines = text_value.splitlines()
            credit_note_number = None
            for label_index, label_line in enumerate(lines):
                if re.fullmatch(r"\s*Tax\s+Credit\s+Note\s+No\.?\s*", label_line, re.I):
                    values = []
                    for value_line in lines[label_index + 1:label_index + 18]:
                        value_match = re.fullmatch(r"\s*[:：]\s*(.*?)\s*", value_line)
                        if value_match and value_match.group(1):
                            values.append(value_match.group(1).strip())
                            if len(values) >= 5:
                                break
                    if values:
                        candidate = re.sub(r"[^A-Za-z0-9]", "", values[0])
                        if candidate.isdigit() and len(candidate) >= 6:
                            credit_note_number = candidate
                    break
            if not credit_note_number:
                continue
            fields_patch = json.dumps({
                "invoice_number_candidate": credit_note_number,
                "document_type_candidate": "TAX_CREDIT_NOTE",
            })
            conn.execute(
                """UPDATE public.AP_UPLOAD_INTAKE_QUEUE
                   SET extraction_result=jsonb_set(
                       COALESCE(extraction_result,'{}'::jsonb),
                       '{fields}',
                       COALESCE(extraction_result->'fields','{}'::jsonb) || %s::jsonb,
                       TRUE
                   ),
                   updated_at=NOW()
                   WHERE intake_id=%s
                     AND processing_status NOT IN ('CLEARED','DELETED','COMPLETED')
                     AND (
                         NULLIF(BTRIM(extraction_result->'fields'->>'invoice_number_candidate'),'') IS NULL
                         OR extraction_result->'fields'->>'invoice_number_candidate'='Invoice number pending'
                     )""",
                (fields_patch, row["intake_id"]),
            )
            recovered += 1
    return {"scanned": scanned, "invoice_numbers_recovered": recovered}

                              THEN (f->>'vat_amount_candidate')::numeric END,
                         0
                     ) AS vat_amount,
                     COALESCE(t.total_amount,
                         CASE WHEN COALESCE(f->>'total_amount_candidate','') ~ '^-?[0-9]+([.][0-9]+)?                     q.uploaded_at::date AS record_date
                   FROM public.AP_UPLOAD_INTAKE_QUEUE q
                   CROSS JOIN LATERAL (SELECT COALESCE(q.extraction_result->'fields','{}'::jsonb) AS f) x
                   LEFT JOIN public.AP_INVOICE_TOTAL_AMT t ON t.intake_id=q.intake_id
                   LEFT JOIN (
                       SELECT intake_id, SUM(COALESCE(vat_amount,0)) AS vat_amount
                       FROM public.AP_INPUT_VAT GROUP BY intake_id
                   ) v ON v.intake_id=q.intake_id
                   WHERE q.processing_status='PENDING_REVIEW'
               ), filtered_pending AS (
                   SELECT * FROM pending_docs
                   WHERE (%s='all') OR
                         (%s='month' AND date_trunc('month',record_date)=date_trunc('month',CURRENT_DATE)) OR
                         (%s='quarter' AND date_trunc('quarter',record_date)=date_trunc('quarter',CURRENT_DATE)) OR
                         (%s='year' AND date_trunc('year',record_date)=date_trunc('year',CURRENT_DATE)) OR
                         (%s='custom' AND (%s::date IS NULL OR record_date >= %s::date)
                                        AND (%s::date IS NULL OR record_date <= %s::date))
               )
               SELECT
                 COALESCE(SUM(ABS(net_amount)) FILTER (WHERE document_type<>'TAX_CREDIT_NOTE'),0) AS pending_purchase_net,
                 COALESCE(SUM(ABS(vat_amount)) FILTER (WHERE document_type<>'TAX_CREDIT_NOTE'),0) AS pending_invoice_vat,
                 COALESCE(SUM(ABS(total_amount)) FILTER (WHERE document_type<>'TAX_CREDIT_NOTE'),0) AS pending_purchase_total,
                 COALESCE(SUM(ABS(net_amount)) FILTER (WHERE document_type='TAX_CREDIT_NOTE'),0) AS pending_return_net,
                 COALESCE(SUM(ABS(vat_amount)) FILTER (WHERE document_type='TAX_CREDIT_NOTE'),0) AS pending_return_vat,
                 COALESCE(SUM(ABS(total_amount)) FILTER (WHERE document_type='TAX_CREDIT_NOTE'),0) AS pending_return_total
               FROM filtered_pending""",
            (period, period, period, period, period,
             date_from, date_from, date_to, date_to),
        ).fetchone()

        # Include current pending-review OCR intake alongside approved AP invoices
        # in the VAT and Purchases-vs-Returns charts. This prevents a dashboard
        # containing only pending invoices from incorrectly displaying "No data".
        # Keep the two invoice states separately available to the dashboard.
        # invoice_vat is the approved/processed amount from AP_INVOICE_SUMMARY.
        values["approved_input_vat"] = float(values["invoice_vat"] or 0)
        values["pending_input_vat"] = float(pending_totals["pending_invoice_vat"] or 0)
        values["invoice_vat"] = values["approved_input_vat"] + values["pending_input_vat"]
        values["return_vat"] += float(pending_totals["pending_return_vat"] or 0)
        values["purchase_net"] += float(pending_totals["pending_purchase_net"] or 0)
        values["return_net"] += float(pending_totals["pending_return_net"] or 0)
        values["purchase_total"] += float(pending_totals["pending_purchase_total"] or 0)
        values["return_total"] += float(pending_totals["pending_return_total"] or 0)
        values["all_purchase_total"] = values["purchase_total"] + float(pending_totals["pending_purchase_total"] or 0)
        values["all_return_total"] = values["return_total"] + float(pending_totals["pending_return_total"] or 0)
        values["all_net_ap"] = values["all_purchase_total"] - values["all_return_total"]

        # Approval status is a current-state distribution, not an event count.
        # Undo Approval requeues the same intake as PENDING_REVIEW; DISTINCT ON
        # with priority prevents that invoice also being counted as REVERSED.
        status_rows = conn.execute(
            """WITH status_rows AS (
                   SELECT q.intake_id::text AS record_key, 'PENDING'::text AS status,
                          q.uploaded_at::date AS record_date, 1 AS priority
                   FROM public.AP_UPLOAD_INTAKE_QUEUE q
                   WHERE q.processing_status='PENDING_REVIEW'
                   UNION ALL
                   SELECT COALESCE(NULLIF(a.event_details->>'intake_id',''),s.invoice_id::text) AS record_key,
                          'APPROVED'::text AS status,
                          COALESCE(s.invoice_date,s.uploaded_at::date) AS record_date, 2 AS priority
                   FROM public.AP_INVOICE_SUMMARY s
                   LEFT JOIN LATERAL (
                       SELECT event_details FROM public.AP_INVOICE_AUDIT_LOG
                       WHERE invoice_id=s.invoice_id AND event_type='INVOICE_APPROVED_AND_SAVED'
                       ORDER BY created_at DESC LIMIT 1
                   ) a ON TRUE
                   WHERE s.approval_status='APPROVED'
                     AND COALESCE(s.deleted_flag,'N')<>'X'
                     AND NOT COALESCE(s.is_duplicate,FALSE)
                     AND NOT COALESCE(s.is_rejected,FALSE)
                     AND COALESCE(s.is_archived,FALSE)=FALSE
                   UNION ALL
                   SELECT COALESCE(NULLIF(r.event_details->>'intake_id',''),s.invoice_id::text) AS record_key,
                          'REVERSED'::text AS status,
                          COALESCE(s.invoice_date,s.uploaded_at::date) AS record_date, 3 AS priority
                   FROM public.AP_INVOICE_SUMMARY s
                   LEFT JOIN LATERAL (
                       SELECT event_details FROM public.AP_INVOICE_AUDIT_LOG
                       WHERE invoice_id=s.invoice_id AND event_type='APPROVAL_REVERSED'
                       ORDER BY created_at DESC LIMIT 1
                   ) r ON TRUE
                   WHERE s.approval_status='REVERSED'
                     AND NOT COALESCE(s.is_duplicate,FALSE)
                     AND NOT COALESCE(s.is_rejected,FALSE)
               ), current_status AS (
                   SELECT DISTINCT ON (record_key) record_key,status,record_date
                   FROM status_rows
                   ORDER BY record_key,priority
               ), filtered_status AS (
                   SELECT * FROM current_status
                   WHERE (%s='all') OR
                         (%s='month' AND date_trunc('month',record_date)=date_trunc('month',CURRENT_DATE)) OR
                         (%s='quarter' AND date_trunc('quarter',record_date)=date_trunc('quarter',CURRENT_DATE)) OR
                         (%s='year' AND date_trunc('year',record_date)=date_trunc('year',CURRENT_DATE)) OR
                         (%s='custom' AND (%s::date IS NULL OR record_date >= %s::date)
                                        AND (%s::date IS NULL OR record_date <= %s::date))
               )
               SELECT COUNT(*) FILTER (WHERE status='PENDING') AS pending,
                      COUNT(*) FILTER (WHERE status='APPROVED') AS approved,
                      COUNT(*) FILTER (WHERE status='REVERSED') AS reversed
               FROM filtered_status""",
            (period, period, period, period, period, date_from, date_from, date_to, date_to),
        ).fetchone()
        values["status_counts"] = {key: int(status_rows[key] or 0) for key in ("pending", "approved", "reversed")}

        # Build the monthly spend series inside the same selected window. The
        # bars show approved purchases less approved returns, by invoice date.
        monthly_rows = conn.execute(
            """WITH docs AS (
                   SELECT COALESCE(s.invoice_date,s.uploaded_at::date) AS record_date,
                          CASE WHEN COALESCE(a.event_details->>'document_type','TAX_INVOICE')='TAX_CREDIT_NOTE'
                                    THEN -CASE WHEN COALESCE(li.item_count,0)>0 THEN li.return_total
                                               ELSE ABS(COALESCE(s.total_amount,0)) END
                               ELSE COALESCE(s.total_amount,0) END AS net_total
                   FROM public.AP_INVOICE_SUMMARY s
                   LEFT JOIN LATERAL (
                        SELECT COUNT(*) AS item_count,
                               ABS(COALESCE(SUM(COALESCE(i.line_total,0)),0)) AS return_total
                        FROM public.AP_INVOICE_ITEMS i WHERE i.invoice_id=s.invoice_id
                    ) li ON TRUE
                    LEFT JOIN LATERAL (
                       SELECT event_details FROM public.AP_INVOICE_AUDIT_LOG
                       WHERE invoice_id=s.invoice_id AND event_type='INVOICE_APPROVED_AND_SAVED'
                       ORDER BY created_at DESC LIMIT 1
                    ) a ON TRUE
                   WHERE COALESCE(s.deleted_flag,'N')<>'X'
                     AND NOT COALESCE(s.is_duplicate,FALSE)
                     AND NOT COALESCE(s.is_rejected,FALSE)
                     AND COALESCE(s.is_archived,FALSE)=FALSE
                     AND COALESCE(s.is_verified,FALSE)=TRUE
                     AND s.processing_status='PROCESSED'
               ), bounds AS (
                   SELECT
                     CASE WHEN %s='month' THEN date_trunc('month',CURRENT_DATE)::date
                          WHEN %s='quarter' THEN date_trunc('quarter',CURRENT_DATE)::date
                          WHEN %s='year' THEN date_trunc('year',CURRENT_DATE)::date
                          WHEN %s='custom' THEN COALESCE(%s::date,MIN(record_date))
                          ELSE MIN(record_date) END AS start_date,
                     CASE WHEN %s='custom' THEN COALESCE(%s::date,CURRENT_DATE)
                          ELSE CURRENT_DATE END AS end_date
                   FROM docs
               ), months AS (
                   SELECT generate_series(
                       date_trunc('month',COALESCE(start_date,CURRENT_DATE)),
                       date_trunc('month',COALESCE(end_date,CURRENT_DATE)),
                       INTERVAL '1 month'
                   ) AS month_start
                   FROM bounds
                   WHERE COALESCE(start_date,CURRENT_DATE)<=COALESCE(end_date,CURRENT_DATE)
               ), monthly_docs AS (
                   SELECT date_trunc('month',d.record_date) AS month_start,
                          SUM(d.net_total) AS amount
                   FROM docs d CROSS JOIN bounds b
                   WHERE d.record_date>=COALESCE(b.start_date,CURRENT_DATE)
                     AND d.record_date<=COALESCE(b.end_date,CURRENT_DATE)
                   GROUP BY 1
               )
               SELECT to_char(m.month_start,'Mon YYYY') AS label,
                      COALESCE(d.amount,0) AS amount
               FROM months m LEFT JOIN monthly_docs d USING(month_start)
               ORDER BY m.month_start""",
            (period, period, period, period, date_from, period, date_to),
        ).fetchall()
        values["monthly_spend"] = [{"label": r["label"], "amount": float(r["amount"] or 0)} for r in monthly_rows]
        return values

def recover_missing_credit_note_references() -> dict[str, int]:
    """Recover credit-note classification/reference from the already-saved TXT.

    Only an explicit Tax Credit Note marker plus a matching credit-note number
    permits changing the audit classification. Financial rows are never updated.
    """
    scanned = 0
    classified = 0
    references_recovered = 0
    with get_connection() as conn:
        rows = conn.execute(
            """SELECT s.invoice_id, s.invoice_number,
                      latest.event_details->>'document_type' AS document_type,
                      q.extracted_text
               FROM public.AP_INVOICE_SUMMARY s
               JOIN LATERAL (
                   SELECT a.event_details
                   FROM public.AP_INVOICE_AUDIT_LOG a
                   WHERE a.invoice_id=s.invoice_id
                     AND a.event_type='INVOICE_APPROVED_AND_SAVED'
                   ORDER BY a.created_at DESC LIMIT 1
               ) latest ON TRUE
               JOIN public.AP_UPLOAD_INTAKE_QUEUE q
                 ON q.intake_id::text=latest.event_details->>'intake_id'
               WHERE COALESCE(s.deleted_flag,'N')<>'X'
                 AND q.extracted_text ILIKE '%CREDIT NOTE%'
                 AND (
                     COALESCE(latest.event_details->>'document_type','')<>'TAX_CREDIT_NOTE'
                     OR NULLIF(BTRIM(latest.event_details->>'additional_reference_number'),'') IS NULL
                 )
               ORDER BY s.uploaded_at DESC"""
        ).fetchall()
        for row in rows:
            scanned += 1
            text_value = str(row.get("extracted_text") or "")
            if not re.search(r"TAX\s+CREDIT\s+NOTE|CREDIT\s+NOTE|CREDIT\s+MEMO", text_value, re.I):
                continue

            # Carrefour's TXT layout lists labels first and their colon-prefixed
            # values afterward: credit note number, order date, credit note date,
            # original invoice reference, reason.
            lines = text_value.splitlines()
            label_index = next(
                (idx for idx, line in enumerate(lines)
                 if re.search(r"Tax\s+Credit\s+Note\s+No\.?", line, re.I)),
                None
            )
            values = []
            if label_index is not None:
                for candidate_line in lines[label_index + 1:label_index + 18]:
                    match = re.fullmatch(r"\s*[:：]\s*(.*?)\s*", candidate_line)
                    if match and match.group(1):
                        values.append(match.group(1).strip())
                        if len(values) >= 5:
                            break

            credit_note_number = re.sub(r"[^A-Za-z0-9]", "", values[0]) if len(values) >= 1 else ""
            reference = re.sub(r"[^A-Za-z0-9]", "", values[3]) if len(values) >= 4 else ""
            registered_number = re.sub(r"[^A-Za-z0-9]", "", str(row.get("invoice_number") or ""))

            # Do not reclassify a different invoice merely because its TXT contains
            # credit-note wording. Require the extracted credit-note number to match.
            if not credit_note_number or not registered_number or credit_note_number != registered_number:
                continue

            updates = {}
            if str(row.get("document_type") or "").upper() != "TAX_CREDIT_NOTE":
                updates["document_type"] = "TAX_CREDIT_NOTE"
            if reference and len(reference) >= 6:
                updates["additional_reference_number"] = reference
            if not updates:
                continue

            conn.execute(
                """UPDATE public.AP_INVOICE_AUDIT_LOG
                   SET event_details=COALESCE(event_details,'{}'::jsonb) || %s::jsonb
                   WHERE invoice_id=%s
                     AND event_type='INVOICE_APPROVED_AND_SAVED'
                     AND created_at=(
                         SELECT MAX(a2.created_at)
                         FROM public.AP_INVOICE_AUDIT_LOG a2
                         WHERE a2.invoice_id=%s
                           AND a2.event_type='INVOICE_APPROVED_AND_SAVED'
                     )""",
                (json.dumps(updates), row["invoice_id"], row["invoice_id"]),
            )
            if "document_type" in updates:
                classified += 1
            if "additional_reference_number" in updates:
                references_recovered += 1
    return {
        "scanned": scanned,
        "classified_as_credit_note": classified,
        "references_recovered": references_recovered,
    }


def recover_missing_pending_credit_note_numbers() -> dict[str, int]:
    """Fill a missing pending credit-note number from its saved TXT only.

    This updates only AP_UPLOAD_INTAKE_QUEUE.extraction_result.fields for a pending
    intake. It never changes AP_INVOICE_SUMMARY, financial values, or invoice status.
    """
    scanned = 0
    recovered = 0
    with get_connection() as conn:
        rows = conn.execute(
            """SELECT intake_id, extracted_text, extraction_result
               FROM public.AP_UPLOAD_INTAKE_QUEUE
               WHERE processing_status NOT IN ('CLEARED','DELETED','COMPLETED')
                 AND extracted_text ILIKE '%TAX CREDIT NOTE%'
                 AND (
                     NULLIF(BTRIM(extraction_result->'fields'->>'invoice_number_candidate'),'') IS NULL
                     OR extraction_result->'fields'->>'invoice_number_candidate'='Invoice number pending'
                 )
               ORDER BY uploaded_at DESC"""
        ).fetchall()
        for row in rows:
            scanned += 1
            text_value = str(row.get("extracted_text") or "")
            lines = text_value.splitlines()
            credit_note_number = None
            for label_index, label_line in enumerate(lines):
                if re.fullmatch(r"\s*Tax\s+Credit\s+Note\s+No\.?\s*", label_line, re.I):
                    values = []
                    for value_line in lines[label_index + 1:label_index + 18]:
                        value_match = re.fullmatch(r"\s*[:：]\s*(.*?)\s*", value_line)
                        if value_match and value_match.group(1):
                            values.append(value_match.group(1).strip())
                            if len(values) >= 5:
                                break
                    if values:
                        candidate = re.sub(r"[^A-Za-z0-9]", "", values[0])
                        if candidate.isdigit() and len(candidate) >= 6:
                            credit_note_number = candidate
                    break
            if not credit_note_number:
                continue
            fields_patch = json.dumps({
                "invoice_number_candidate": credit_note_number,
                "document_type_candidate": "TAX_CREDIT_NOTE",
            })
            conn.execute(
                """UPDATE public.AP_UPLOAD_INTAKE_QUEUE
                   SET extraction_result=jsonb_set(
                       COALESCE(extraction_result,'{}'::jsonb),
                       '{fields}',
                       COALESCE(extraction_result->'fields','{}'::jsonb) || %s::jsonb,
                       TRUE
                   ),
                   updated_at=NOW()
                   WHERE intake_id=%s
                     AND processing_status NOT IN ('CLEARED','DELETED','COMPLETED')
                     AND (
                         NULLIF(BTRIM(extraction_result->'fields'->>'invoice_number_candidate'),'') IS NULL
                         OR extraction_result->'fields'->>'invoice_number_candidate'='Invoice number pending'
                     )""",
                (fields_patch, row["intake_id"]),
            )
            recovered += 1
    return {"scanned": scanned, "invoice_numbers_recovered": recovered}

                              THEN (f->>'total_amount_candidate')::numeric END,
                         COALESCE(t.net_amount,
                             CASE WHEN COALESCE(f->>'net_amount_candidate','') ~ '^-?[0-9]+([.][0-9]+)?                     q.uploaded_at::date AS record_date
                   FROM public.AP_UPLOAD_INTAKE_QUEUE q
                   CROSS JOIN LATERAL (SELECT COALESCE(q.extraction_result->'fields','{}'::jsonb) AS f) x
                   LEFT JOIN public.AP_INVOICE_TOTAL_AMT t ON t.intake_id=q.intake_id
                   LEFT JOIN (
                       SELECT intake_id, SUM(COALESCE(vat_amount,0)) AS vat_amount
                       FROM public.AP_INPUT_VAT GROUP BY intake_id
                   ) v ON v.intake_id=q.intake_id
                   WHERE q.processing_status='PENDING_REVIEW'
               ), filtered_pending AS (
                   SELECT * FROM pending_docs
                   WHERE (%s='all') OR
                         (%s='month' AND date_trunc('month',record_date)=date_trunc('month',CURRENT_DATE)) OR
                         (%s='quarter' AND date_trunc('quarter',record_date)=date_trunc('quarter',CURRENT_DATE)) OR
                         (%s='year' AND date_trunc('year',record_date)=date_trunc('year',CURRENT_DATE)) OR
                         (%s='custom' AND (%s::date IS NULL OR record_date >= %s::date)
                                        AND (%s::date IS NULL OR record_date <= %s::date))
               )
               SELECT
                 COALESCE(SUM(ABS(net_amount)) FILTER (WHERE document_type<>'TAX_CREDIT_NOTE'),0) AS pending_purchase_net,
                 COALESCE(SUM(ABS(vat_amount)) FILTER (WHERE document_type<>'TAX_CREDIT_NOTE'),0) AS pending_invoice_vat,
                 COALESCE(SUM(ABS(total_amount)) FILTER (WHERE document_type<>'TAX_CREDIT_NOTE'),0) AS pending_purchase_total,
                 COALESCE(SUM(ABS(net_amount)) FILTER (WHERE document_type='TAX_CREDIT_NOTE'),0) AS pending_return_net,
                 COALESCE(SUM(ABS(vat_amount)) FILTER (WHERE document_type='TAX_CREDIT_NOTE'),0) AS pending_return_vat,
                 COALESCE(SUM(ABS(total_amount)) FILTER (WHERE document_type='TAX_CREDIT_NOTE'),0) AS pending_return_total
               FROM filtered_pending""",
            (period, period, period, period, period,
             date_from, date_from, date_to, date_to),
        ).fetchone()

        # Include current pending-review OCR intake alongside approved AP invoices
        # in the VAT and Purchases-vs-Returns charts. This prevents a dashboard
        # containing only pending invoices from incorrectly displaying "No data".
        # Keep the two invoice states separately available to the dashboard.
        # invoice_vat is the approved/processed amount from AP_INVOICE_SUMMARY.
        values["approved_input_vat"] = float(values["invoice_vat"] or 0)
        values["pending_input_vat"] = float(pending_totals["pending_invoice_vat"] or 0)
        values["invoice_vat"] = values["approved_input_vat"] + values["pending_input_vat"]
        values["return_vat"] += float(pending_totals["pending_return_vat"] or 0)
        values["purchase_net"] += float(pending_totals["pending_purchase_net"] or 0)
        values["return_net"] += float(pending_totals["pending_return_net"] or 0)
        values["purchase_total"] += float(pending_totals["pending_purchase_total"] or 0)
        values["return_total"] += float(pending_totals["pending_return_total"] or 0)
        values["all_purchase_total"] = values["purchase_total"] + float(pending_totals["pending_purchase_total"] or 0)
        values["all_return_total"] = values["return_total"] + float(pending_totals["pending_return_total"] or 0)
        values["all_net_ap"] = values["all_purchase_total"] - values["all_return_total"]

        # Approval status is a current-state distribution, not an event count.
        # Undo Approval requeues the same intake as PENDING_REVIEW; DISTINCT ON
        # with priority prevents that invoice also being counted as REVERSED.
        status_rows = conn.execute(
            """WITH status_rows AS (
                   SELECT q.intake_id::text AS record_key, 'PENDING'::text AS status,
                          q.uploaded_at::date AS record_date, 1 AS priority
                   FROM public.AP_UPLOAD_INTAKE_QUEUE q
                   WHERE q.processing_status='PENDING_REVIEW'
                   UNION ALL
                   SELECT COALESCE(NULLIF(a.event_details->>'intake_id',''),s.invoice_id::text) AS record_key,
                          'APPROVED'::text AS status,
                          COALESCE(s.invoice_date,s.uploaded_at::date) AS record_date, 2 AS priority
                   FROM public.AP_INVOICE_SUMMARY s
                   LEFT JOIN LATERAL (
                       SELECT event_details FROM public.AP_INVOICE_AUDIT_LOG
                       WHERE invoice_id=s.invoice_id AND event_type='INVOICE_APPROVED_AND_SAVED'
                       ORDER BY created_at DESC LIMIT 1
                   ) a ON TRUE
                   WHERE s.approval_status='APPROVED'
                     AND COALESCE(s.deleted_flag,'N')<>'X'
                     AND NOT COALESCE(s.is_duplicate,FALSE)
                     AND NOT COALESCE(s.is_rejected,FALSE)
                     AND COALESCE(s.is_archived,FALSE)=FALSE
                   UNION ALL
                   SELECT COALESCE(NULLIF(r.event_details->>'intake_id',''),s.invoice_id::text) AS record_key,
                          'REVERSED'::text AS status,
                          COALESCE(s.invoice_date,s.uploaded_at::date) AS record_date, 3 AS priority
                   FROM public.AP_INVOICE_SUMMARY s
                   LEFT JOIN LATERAL (
                       SELECT event_details FROM public.AP_INVOICE_AUDIT_LOG
                       WHERE invoice_id=s.invoice_id AND event_type='APPROVAL_REVERSED'
                       ORDER BY created_at DESC LIMIT 1
                   ) r ON TRUE
                   WHERE s.approval_status='REVERSED'
                     AND NOT COALESCE(s.is_duplicate,FALSE)
                     AND NOT COALESCE(s.is_rejected,FALSE)
               ), current_status AS (
                   SELECT DISTINCT ON (record_key) record_key,status,record_date
                   FROM status_rows
                   ORDER BY record_key,priority
               ), filtered_status AS (
                   SELECT * FROM current_status
                   WHERE (%s='all') OR
                         (%s='month' AND date_trunc('month',record_date)=date_trunc('month',CURRENT_DATE)) OR
                         (%s='quarter' AND date_trunc('quarter',record_date)=date_trunc('quarter',CURRENT_DATE)) OR
                         (%s='year' AND date_trunc('year',record_date)=date_trunc('year',CURRENT_DATE)) OR
                         (%s='custom' AND (%s::date IS NULL OR record_date >= %s::date)
                                        AND (%s::date IS NULL OR record_date <= %s::date))
               )
               SELECT COUNT(*) FILTER (WHERE status='PENDING') AS pending,
                      COUNT(*) FILTER (WHERE status='APPROVED') AS approved,
                      COUNT(*) FILTER (WHERE status='REVERSED') AS reversed
               FROM filtered_status""",
            (period, period, period, period, period, date_from, date_from, date_to, date_to),
        ).fetchone()
        values["status_counts"] = {key: int(status_rows[key] or 0) for key in ("pending", "approved", "reversed")}

        # Build the monthly spend series inside the same selected window. The
        # bars show approved purchases less approved returns, by invoice date.
        monthly_rows = conn.execute(
            """WITH docs AS (
                   SELECT COALESCE(s.invoice_date,s.uploaded_at::date) AS record_date,
                          CASE WHEN COALESCE(a.event_details->>'document_type','TAX_INVOICE')='TAX_CREDIT_NOTE'
                                    THEN -CASE WHEN COALESCE(li.item_count,0)>0 THEN li.return_total
                                               ELSE ABS(COALESCE(s.total_amount,0)) END
                               ELSE COALESCE(s.total_amount,0) END AS net_total
                   FROM public.AP_INVOICE_SUMMARY s
                   LEFT JOIN LATERAL (
                        SELECT COUNT(*) AS item_count,
                               ABS(COALESCE(SUM(COALESCE(i.line_total,0)),0)) AS return_total
                        FROM public.AP_INVOICE_ITEMS i WHERE i.invoice_id=s.invoice_id
                    ) li ON TRUE
                    LEFT JOIN LATERAL (
                       SELECT event_details FROM public.AP_INVOICE_AUDIT_LOG
                       WHERE invoice_id=s.invoice_id AND event_type='INVOICE_APPROVED_AND_SAVED'
                       ORDER BY created_at DESC LIMIT 1
                    ) a ON TRUE
                   WHERE COALESCE(s.deleted_flag,'N')<>'X'
                     AND NOT COALESCE(s.is_duplicate,FALSE)
                     AND NOT COALESCE(s.is_rejected,FALSE)
                     AND COALESCE(s.is_archived,FALSE)=FALSE
                     AND COALESCE(s.is_verified,FALSE)=TRUE
                     AND s.processing_status='PROCESSED'
               ), bounds AS (
                   SELECT
                     CASE WHEN %s='month' THEN date_trunc('month',CURRENT_DATE)::date
                          WHEN %s='quarter' THEN date_trunc('quarter',CURRENT_DATE)::date
                          WHEN %s='year' THEN date_trunc('year',CURRENT_DATE)::date
                          WHEN %s='custom' THEN COALESCE(%s::date,MIN(record_date))
                          ELSE MIN(record_date) END AS start_date,
                     CASE WHEN %s='custom' THEN COALESCE(%s::date,CURRENT_DATE)
                          ELSE CURRENT_DATE END AS end_date
                   FROM docs
               ), months AS (
                   SELECT generate_series(
                       date_trunc('month',COALESCE(start_date,CURRENT_DATE)),
                       date_trunc('month',COALESCE(end_date,CURRENT_DATE)),
                       INTERVAL '1 month'
                   ) AS month_start
                   FROM bounds
                   WHERE COALESCE(start_date,CURRENT_DATE)<=COALESCE(end_date,CURRENT_DATE)
               ), monthly_docs AS (
                   SELECT date_trunc('month',d.record_date) AS month_start,
                          SUM(d.net_total) AS amount
                   FROM docs d CROSS JOIN bounds b
                   WHERE d.record_date>=COALESCE(b.start_date,CURRENT_DATE)
                     AND d.record_date<=COALESCE(b.end_date,CURRENT_DATE)
                   GROUP BY 1
               )
               SELECT to_char(m.month_start,'Mon YYYY') AS label,
                      COALESCE(d.amount,0) AS amount
               FROM months m LEFT JOIN monthly_docs d USING(month_start)
               ORDER BY m.month_start""",
            (period, period, period, period, date_from, period, date_to),
        ).fetchall()
        values["monthly_spend"] = [{"label": r["label"], "amount": float(r["amount"] or 0)} for r in monthly_rows]
        return values

def recover_missing_credit_note_references() -> dict[str, int]:
    """Recover credit-note classification/reference from the already-saved TXT.

    Only an explicit Tax Credit Note marker plus a matching credit-note number
    permits changing the audit classification. Financial rows are never updated.
    """
    scanned = 0
    classified = 0
    references_recovered = 0
    with get_connection() as conn:
        rows = conn.execute(
            """SELECT s.invoice_id, s.invoice_number,
                      latest.event_details->>'document_type' AS document_type,
                      q.extracted_text
               FROM public.AP_INVOICE_SUMMARY s
               JOIN LATERAL (
                   SELECT a.event_details
                   FROM public.AP_INVOICE_AUDIT_LOG a
                   WHERE a.invoice_id=s.invoice_id
                     AND a.event_type='INVOICE_APPROVED_AND_SAVED'
                   ORDER BY a.created_at DESC LIMIT 1
               ) latest ON TRUE
               JOIN public.AP_UPLOAD_INTAKE_QUEUE q
                 ON q.intake_id::text=latest.event_details->>'intake_id'
               WHERE COALESCE(s.deleted_flag,'N')<>'X'
                 AND q.extracted_text ILIKE '%CREDIT NOTE%'
                 AND (
                     COALESCE(latest.event_details->>'document_type','')<>'TAX_CREDIT_NOTE'
                     OR NULLIF(BTRIM(latest.event_details->>'additional_reference_number'),'') IS NULL
                 )
               ORDER BY s.uploaded_at DESC"""
        ).fetchall()
        for row in rows:
            scanned += 1
            text_value = str(row.get("extracted_text") or "")
            if not re.search(r"TAX\s+CREDIT\s+NOTE|CREDIT\s+NOTE|CREDIT\s+MEMO", text_value, re.I):
                continue

            # Carrefour's TXT layout lists labels first and their colon-prefixed
            # values afterward: credit note number, order date, credit note date,
            # original invoice reference, reason.
            lines = text_value.splitlines()
            label_index = next(
                (idx for idx, line in enumerate(lines)
                 if re.search(r"Tax\s+Credit\s+Note\s+No\.?", line, re.I)),
                None
            )
            values = []
            if label_index is not None:
                for candidate_line in lines[label_index + 1:label_index + 18]:
                    match = re.fullmatch(r"\s*[:：]\s*(.*?)\s*", candidate_line)
                    if match and match.group(1):
                        values.append(match.group(1).strip())
                        if len(values) >= 5:
                            break

            credit_note_number = re.sub(r"[^A-Za-z0-9]", "", values[0]) if len(values) >= 1 else ""
            reference = re.sub(r"[^A-Za-z0-9]", "", values[3]) if len(values) >= 4 else ""
            registered_number = re.sub(r"[^A-Za-z0-9]", "", str(row.get("invoice_number") or ""))

            # Do not reclassify a different invoice merely because its TXT contains
            # credit-note wording. Require the extracted credit-note number to match.
            if not credit_note_number or not registered_number or credit_note_number != registered_number:
                continue

            updates = {}
            if str(row.get("document_type") or "").upper() != "TAX_CREDIT_NOTE":
                updates["document_type"] = "TAX_CREDIT_NOTE"
            if reference and len(reference) >= 6:
                updates["additional_reference_number"] = reference
            if not updates:
                continue

            conn.execute(
                """UPDATE public.AP_INVOICE_AUDIT_LOG
                   SET event_details=COALESCE(event_details,'{}'::jsonb) || %s::jsonb
                   WHERE invoice_id=%s
                     AND event_type='INVOICE_APPROVED_AND_SAVED'
                     AND created_at=(
                         SELECT MAX(a2.created_at)
                         FROM public.AP_INVOICE_AUDIT_LOG a2
                         WHERE a2.invoice_id=%s
                           AND a2.event_type='INVOICE_APPROVED_AND_SAVED'
                     )""",
                (json.dumps(updates), row["invoice_id"], row["invoice_id"]),
            )
            if "document_type" in updates:
                classified += 1
            if "additional_reference_number" in updates:
                references_recovered += 1
    return {
        "scanned": scanned,
        "classified_as_credit_note": classified,
        "references_recovered": references_recovered,
    }


def recover_missing_pending_credit_note_numbers() -> dict[str, int]:
    """Fill a missing pending credit-note number from its saved TXT only.

    This updates only AP_UPLOAD_INTAKE_QUEUE.extraction_result.fields for a pending
    intake. It never changes AP_INVOICE_SUMMARY, financial values, or invoice status.
    """
    scanned = 0
    recovered = 0
    with get_connection() as conn:
        rows = conn.execute(
            """SELECT intake_id, extracted_text, extraction_result
               FROM public.AP_UPLOAD_INTAKE_QUEUE
               WHERE processing_status NOT IN ('CLEARED','DELETED','COMPLETED')
                 AND extracted_text ILIKE '%TAX CREDIT NOTE%'
                 AND (
                     NULLIF(BTRIM(extraction_result->'fields'->>'invoice_number_candidate'),'') IS NULL
                     OR extraction_result->'fields'->>'invoice_number_candidate'='Invoice number pending'
                 )
               ORDER BY uploaded_at DESC"""
        ).fetchall()
        for row in rows:
            scanned += 1
            text_value = str(row.get("extracted_text") or "")
            lines = text_value.splitlines()
            credit_note_number = None
            for label_index, label_line in enumerate(lines):
                if re.fullmatch(r"\s*Tax\s+Credit\s+Note\s+No\.?\s*", label_line, re.I):
                    values = []
                    for value_line in lines[label_index + 1:label_index + 18]:
                        value_match = re.fullmatch(r"\s*[:：]\s*(.*?)\s*", value_line)
                        if value_match and value_match.group(1):
                            values.append(value_match.group(1).strip())
                            if len(values) >= 5:
                                break
                    if values:
                        candidate = re.sub(r"[^A-Za-z0-9]", "", values[0])
                        if candidate.isdigit() and len(candidate) >= 6:
                            credit_note_number = candidate
                    break
            if not credit_note_number:
                continue
            fields_patch = json.dumps({
                "invoice_number_candidate": credit_note_number,
                "document_type_candidate": "TAX_CREDIT_NOTE",
            })
            conn.execute(
                """UPDATE public.AP_UPLOAD_INTAKE_QUEUE
                   SET extraction_result=jsonb_set(
                       COALESCE(extraction_result,'{}'::jsonb),
                       '{fields}',
                       COALESCE(extraction_result->'fields','{}'::jsonb) || %s::jsonb,
                       TRUE
                   ),
                   updated_at=NOW()
                   WHERE intake_id=%s
                     AND processing_status NOT IN ('CLEARED','DELETED','COMPLETED')
                     AND (
                         NULLIF(BTRIM(extraction_result->'fields'->>'invoice_number_candidate'),'') IS NULL
                         OR extraction_result->'fields'->>'invoice_number_candidate'='Invoice number pending'
                     )""",
                (fields_patch, row["intake_id"]),
            )
            recovered += 1
    return {"scanned": scanned, "invoice_numbers_recovered": recovered}

                                  THEN (f->>'net_amount_candidate')::numeric END,
                             0
                         ) + COALESCE(v.vat_amount,t.vat_amount,
                             CASE WHEN COALESCE(f->>'vat_amount_candidate','') ~ '^-?[0-9]+([.][0-9]+)?                     q.uploaded_at::date AS record_date
                   FROM public.AP_UPLOAD_INTAKE_QUEUE q
                   CROSS JOIN LATERAL (SELECT COALESCE(q.extraction_result->'fields','{}'::jsonb) AS f) x
                   LEFT JOIN public.AP_INVOICE_TOTAL_AMT t ON t.intake_id=q.intake_id
                   LEFT JOIN (
                       SELECT intake_id, SUM(COALESCE(vat_amount,0)) AS vat_amount
                       FROM public.AP_INPUT_VAT GROUP BY intake_id
                   ) v ON v.intake_id=q.intake_id
                   WHERE q.processing_status='PENDING_REVIEW'
               ), filtered_pending AS (
                   SELECT * FROM pending_docs
                   WHERE (%s='all') OR
                         (%s='month' AND date_trunc('month',record_date)=date_trunc('month',CURRENT_DATE)) OR
                         (%s='quarter' AND date_trunc('quarter',record_date)=date_trunc('quarter',CURRENT_DATE)) OR
                         (%s='year' AND date_trunc('year',record_date)=date_trunc('year',CURRENT_DATE)) OR
                         (%s='custom' AND (%s::date IS NULL OR record_date >= %s::date)
                                        AND (%s::date IS NULL OR record_date <= %s::date))
               )
               SELECT
                 COALESCE(SUM(ABS(net_amount)) FILTER (WHERE document_type<>'TAX_CREDIT_NOTE'),0) AS pending_purchase_net,
                 COALESCE(SUM(ABS(vat_amount)) FILTER (WHERE document_type<>'TAX_CREDIT_NOTE'),0) AS pending_invoice_vat,
                 COALESCE(SUM(ABS(total_amount)) FILTER (WHERE document_type<>'TAX_CREDIT_NOTE'),0) AS pending_purchase_total,
                 COALESCE(SUM(ABS(net_amount)) FILTER (WHERE document_type='TAX_CREDIT_NOTE'),0) AS pending_return_net,
                 COALESCE(SUM(ABS(vat_amount)) FILTER (WHERE document_type='TAX_CREDIT_NOTE'),0) AS pending_return_vat,
                 COALESCE(SUM(ABS(total_amount)) FILTER (WHERE document_type='TAX_CREDIT_NOTE'),0) AS pending_return_total
               FROM filtered_pending""",
            (period, period, period, period, period,
             date_from, date_from, date_to, date_to),
        ).fetchone()

        # Include current pending-review OCR intake alongside approved AP invoices
        # in the VAT and Purchases-vs-Returns charts. This prevents a dashboard
        # containing only pending invoices from incorrectly displaying "No data".
        # Keep the two invoice states separately available to the dashboard.
        # invoice_vat is the approved/processed amount from AP_INVOICE_SUMMARY.
        values["approved_input_vat"] = float(values["invoice_vat"] or 0)
        values["pending_input_vat"] = float(pending_totals["pending_invoice_vat"] or 0)
        values["invoice_vat"] = values["approved_input_vat"] + values["pending_input_vat"]
        values["return_vat"] += float(pending_totals["pending_return_vat"] or 0)
        values["purchase_net"] += float(pending_totals["pending_purchase_net"] or 0)
        values["return_net"] += float(pending_totals["pending_return_net"] or 0)
        values["purchase_total"] += float(pending_totals["pending_purchase_total"] or 0)
        values["return_total"] += float(pending_totals["pending_return_total"] or 0)
        values["all_purchase_total"] = values["purchase_total"] + float(pending_totals["pending_purchase_total"] or 0)
        values["all_return_total"] = values["return_total"] + float(pending_totals["pending_return_total"] or 0)
        values["all_net_ap"] = values["all_purchase_total"] - values["all_return_total"]

        # Approval status is a current-state distribution, not an event count.
        # Undo Approval requeues the same intake as PENDING_REVIEW; DISTINCT ON
        # with priority prevents that invoice also being counted as REVERSED.
        status_rows = conn.execute(
            """WITH status_rows AS (
                   SELECT q.intake_id::text AS record_key, 'PENDING'::text AS status,
                          q.uploaded_at::date AS record_date, 1 AS priority
                   FROM public.AP_UPLOAD_INTAKE_QUEUE q
                   WHERE q.processing_status='PENDING_REVIEW'
                   UNION ALL
                   SELECT COALESCE(NULLIF(a.event_details->>'intake_id',''),s.invoice_id::text) AS record_key,
                          'APPROVED'::text AS status,
                          COALESCE(s.invoice_date,s.uploaded_at::date) AS record_date, 2 AS priority
                   FROM public.AP_INVOICE_SUMMARY s
                   LEFT JOIN LATERAL (
                       SELECT event_details FROM public.AP_INVOICE_AUDIT_LOG
                       WHERE invoice_id=s.invoice_id AND event_type='INVOICE_APPROVED_AND_SAVED'
                       ORDER BY created_at DESC LIMIT 1
                   ) a ON TRUE
                   WHERE s.approval_status='APPROVED'
                     AND COALESCE(s.deleted_flag,'N')<>'X'
                     AND NOT COALESCE(s.is_duplicate,FALSE)
                     AND NOT COALESCE(s.is_rejected,FALSE)
                     AND COALESCE(s.is_archived,FALSE)=FALSE
                   UNION ALL
                   SELECT COALESCE(NULLIF(r.event_details->>'intake_id',''),s.invoice_id::text) AS record_key,
                          'REVERSED'::text AS status,
                          COALESCE(s.invoice_date,s.uploaded_at::date) AS record_date, 3 AS priority
                   FROM public.AP_INVOICE_SUMMARY s
                   LEFT JOIN LATERAL (
                       SELECT event_details FROM public.AP_INVOICE_AUDIT_LOG
                       WHERE invoice_id=s.invoice_id AND event_type='APPROVAL_REVERSED'
                       ORDER BY created_at DESC LIMIT 1
                   ) r ON TRUE
                   WHERE s.approval_status='REVERSED'
                     AND NOT COALESCE(s.is_duplicate,FALSE)
                     AND NOT COALESCE(s.is_rejected,FALSE)
               ), current_status AS (
                   SELECT DISTINCT ON (record_key) record_key,status,record_date
                   FROM status_rows
                   ORDER BY record_key,priority
               ), filtered_status AS (
                   SELECT * FROM current_status
                   WHERE (%s='all') OR
                         (%s='month' AND date_trunc('month',record_date)=date_trunc('month',CURRENT_DATE)) OR
                         (%s='quarter' AND date_trunc('quarter',record_date)=date_trunc('quarter',CURRENT_DATE)) OR
                         (%s='year' AND date_trunc('year',record_date)=date_trunc('year',CURRENT_DATE)) OR
                         (%s='custom' AND (%s::date IS NULL OR record_date >= %s::date)
                                        AND (%s::date IS NULL OR record_date <= %s::date))
               )
               SELECT COUNT(*) FILTER (WHERE status='PENDING') AS pending,
                      COUNT(*) FILTER (WHERE status='APPROVED') AS approved,
                      COUNT(*) FILTER (WHERE status='REVERSED') AS reversed
               FROM filtered_status""",
            (period, period, period, period, period, date_from, date_from, date_to, date_to),
        ).fetchone()
        values["status_counts"] = {key: int(status_rows[key] or 0) for key in ("pending", "approved", "reversed")}

        # Build the monthly spend series inside the same selected window. The
        # bars show approved purchases less approved returns, by invoice date.
        monthly_rows = conn.execute(
            """WITH docs AS (
                   SELECT COALESCE(s.invoice_date,s.uploaded_at::date) AS record_date,
                          CASE WHEN COALESCE(a.event_details->>'document_type','TAX_INVOICE')='TAX_CREDIT_NOTE'
                                    THEN -CASE WHEN COALESCE(li.item_count,0)>0 THEN li.return_total
                                               ELSE ABS(COALESCE(s.total_amount,0)) END
                               ELSE COALESCE(s.total_amount,0) END AS net_total
                   FROM public.AP_INVOICE_SUMMARY s
                   LEFT JOIN LATERAL (
                        SELECT COUNT(*) AS item_count,
                               ABS(COALESCE(SUM(COALESCE(i.line_total,0)),0)) AS return_total
                        FROM public.AP_INVOICE_ITEMS i WHERE i.invoice_id=s.invoice_id
                    ) li ON TRUE
                    LEFT JOIN LATERAL (
                       SELECT event_details FROM public.AP_INVOICE_AUDIT_LOG
                       WHERE invoice_id=s.invoice_id AND event_type='INVOICE_APPROVED_AND_SAVED'
                       ORDER BY created_at DESC LIMIT 1
                    ) a ON TRUE
                   WHERE COALESCE(s.deleted_flag,'N')<>'X'
                     AND NOT COALESCE(s.is_duplicate,FALSE)
                     AND NOT COALESCE(s.is_rejected,FALSE)
                     AND COALESCE(s.is_archived,FALSE)=FALSE
                     AND COALESCE(s.is_verified,FALSE)=TRUE
                     AND s.processing_status='PROCESSED'
               ), bounds AS (
                   SELECT
                     CASE WHEN %s='month' THEN date_trunc('month',CURRENT_DATE)::date
                          WHEN %s='quarter' THEN date_trunc('quarter',CURRENT_DATE)::date
                          WHEN %s='year' THEN date_trunc('year',CURRENT_DATE)::date
                          WHEN %s='custom' THEN COALESCE(%s::date,MIN(record_date))
                          ELSE MIN(record_date) END AS start_date,
                     CASE WHEN %s='custom' THEN COALESCE(%s::date,CURRENT_DATE)
                          ELSE CURRENT_DATE END AS end_date
                   FROM docs
               ), months AS (
                   SELECT generate_series(
                       date_trunc('month',COALESCE(start_date,CURRENT_DATE)),
                       date_trunc('month',COALESCE(end_date,CURRENT_DATE)),
                       INTERVAL '1 month'
                   ) AS month_start
                   FROM bounds
                   WHERE COALESCE(start_date,CURRENT_DATE)<=COALESCE(end_date,CURRENT_DATE)
               ), monthly_docs AS (
                   SELECT date_trunc('month',d.record_date) AS month_start,
                          SUM(d.net_total) AS amount
                   FROM docs d CROSS JOIN bounds b
                   WHERE d.record_date>=COALESCE(b.start_date,CURRENT_DATE)
                     AND d.record_date<=COALESCE(b.end_date,CURRENT_DATE)
                   GROUP BY 1
               )
               SELECT to_char(m.month_start,'Mon YYYY') AS label,
                      COALESCE(d.amount,0) AS amount
               FROM months m LEFT JOIN monthly_docs d USING(month_start)
               ORDER BY m.month_start""",
            (period, period, period, period, date_from, period, date_to),
        ).fetchall()
        values["monthly_spend"] = [{"label": r["label"], "amount": float(r["amount"] or 0)} for r in monthly_rows]
        return values

def recover_missing_credit_note_references() -> dict[str, int]:
    """Recover credit-note classification/reference from the already-saved TXT.

    Only an explicit Tax Credit Note marker plus a matching credit-note number
    permits changing the audit classification. Financial rows are never updated.
    """
    scanned = 0
    classified = 0
    references_recovered = 0
    with get_connection() as conn:
        rows = conn.execute(
            """SELECT s.invoice_id, s.invoice_number,
                      latest.event_details->>'document_type' AS document_type,
                      q.extracted_text
               FROM public.AP_INVOICE_SUMMARY s
               JOIN LATERAL (
                   SELECT a.event_details
                   FROM public.AP_INVOICE_AUDIT_LOG a
                   WHERE a.invoice_id=s.invoice_id
                     AND a.event_type='INVOICE_APPROVED_AND_SAVED'
                   ORDER BY a.created_at DESC LIMIT 1
               ) latest ON TRUE
               JOIN public.AP_UPLOAD_INTAKE_QUEUE q
                 ON q.intake_id::text=latest.event_details->>'intake_id'
               WHERE COALESCE(s.deleted_flag,'N')<>'X'
                 AND q.extracted_text ILIKE '%CREDIT NOTE%'
                 AND (
                     COALESCE(latest.event_details->>'document_type','')<>'TAX_CREDIT_NOTE'
                     OR NULLIF(BTRIM(latest.event_details->>'additional_reference_number'),'') IS NULL
                 )
               ORDER BY s.uploaded_at DESC"""
        ).fetchall()
        for row in rows:
            scanned += 1
            text_value = str(row.get("extracted_text") or "")
            if not re.search(r"TAX\s+CREDIT\s+NOTE|CREDIT\s+NOTE|CREDIT\s+MEMO", text_value, re.I):
                continue

            # Carrefour's TXT layout lists labels first and their colon-prefixed
            # values afterward: credit note number, order date, credit note date,
            # original invoice reference, reason.
            lines = text_value.splitlines()
            label_index = next(
                (idx for idx, line in enumerate(lines)
                 if re.search(r"Tax\s+Credit\s+Note\s+No\.?", line, re.I)),
                None
            )
            values = []
            if label_index is not None:
                for candidate_line in lines[label_index + 1:label_index + 18]:
                    match = re.fullmatch(r"\s*[:：]\s*(.*?)\s*", candidate_line)
                    if match and match.group(1):
                        values.append(match.group(1).strip())
                        if len(values) >= 5:
                            break

            credit_note_number = re.sub(r"[^A-Za-z0-9]", "", values[0]) if len(values) >= 1 else ""
            reference = re.sub(r"[^A-Za-z0-9]", "", values[3]) if len(values) >= 4 else ""
            registered_number = re.sub(r"[^A-Za-z0-9]", "", str(row.get("invoice_number") or ""))

            # Do not reclassify a different invoice merely because its TXT contains
            # credit-note wording. Require the extracted credit-note number to match.
            if not credit_note_number or not registered_number or credit_note_number != registered_number:
                continue

            updates = {}
            if str(row.get("document_type") or "").upper() != "TAX_CREDIT_NOTE":
                updates["document_type"] = "TAX_CREDIT_NOTE"
            if reference and len(reference) >= 6:
                updates["additional_reference_number"] = reference
            if not updates:
                continue

            conn.execute(
                """UPDATE public.AP_INVOICE_AUDIT_LOG
                   SET event_details=COALESCE(event_details,'{}'::jsonb) || %s::jsonb
                   WHERE invoice_id=%s
                     AND event_type='INVOICE_APPROVED_AND_SAVED'
                     AND created_at=(
                         SELECT MAX(a2.created_at)
                         FROM public.AP_INVOICE_AUDIT_LOG a2
                         WHERE a2.invoice_id=%s
                           AND a2.event_type='INVOICE_APPROVED_AND_SAVED'
                     )""",
                (json.dumps(updates), row["invoice_id"], row["invoice_id"]),
            )
            if "document_type" in updates:
                classified += 1
            if "additional_reference_number" in updates:
                references_recovered += 1
    return {
        "scanned": scanned,
        "classified_as_credit_note": classified,
        "references_recovered": references_recovered,
    }


def recover_missing_pending_credit_note_numbers() -> dict[str, int]:
    """Fill a missing pending credit-note number from its saved TXT only.

    This updates only AP_UPLOAD_INTAKE_QUEUE.extraction_result.fields for a pending
    intake. It never changes AP_INVOICE_SUMMARY, financial values, or invoice status.
    """
    scanned = 0
    recovered = 0
    with get_connection() as conn:
        rows = conn.execute(
            """SELECT intake_id, extracted_text, extraction_result
               FROM public.AP_UPLOAD_INTAKE_QUEUE
               WHERE processing_status NOT IN ('CLEARED','DELETED','COMPLETED')
                 AND extracted_text ILIKE '%TAX CREDIT NOTE%'
                 AND (
                     NULLIF(BTRIM(extraction_result->'fields'->>'invoice_number_candidate'),'') IS NULL
                     OR extraction_result->'fields'->>'invoice_number_candidate'='Invoice number pending'
                 )
               ORDER BY uploaded_at DESC"""
        ).fetchall()
        for row in rows:
            scanned += 1
            text_value = str(row.get("extracted_text") or "")
            lines = text_value.splitlines()
            credit_note_number = None
            for label_index, label_line in enumerate(lines):
                if re.fullmatch(r"\s*Tax\s+Credit\s+Note\s+No\.?\s*", label_line, re.I):
                    values = []
                    for value_line in lines[label_index + 1:label_index + 18]:
                        value_match = re.fullmatch(r"\s*[:：]\s*(.*?)\s*", value_line)
                        if value_match and value_match.group(1):
                            values.append(value_match.group(1).strip())
                            if len(values) >= 5:
                                break
                    if values:
                        candidate = re.sub(r"[^A-Za-z0-9]", "", values[0])
                        if candidate.isdigit() and len(candidate) >= 6:
                            credit_note_number = candidate
                    break
            if not credit_note_number:
                continue
            fields_patch = json.dumps({
                "invoice_number_candidate": credit_note_number,
                "document_type_candidate": "TAX_CREDIT_NOTE",
            })
            conn.execute(
                """UPDATE public.AP_UPLOAD_INTAKE_QUEUE
                   SET extraction_result=jsonb_set(
                       COALESCE(extraction_result,'{}'::jsonb),
                       '{fields}',
                       COALESCE(extraction_result->'fields','{}'::jsonb) || %s::jsonb,
                       TRUE
                   ),
                   updated_at=NOW()
                   WHERE intake_id=%s
                     AND processing_status NOT IN ('CLEARED','DELETED','COMPLETED')
                     AND (
                         NULLIF(BTRIM(extraction_result->'fields'->>'invoice_number_candidate'),'') IS NULL
                         OR extraction_result->'fields'->>'invoice_number_candidate'='Invoice number pending'
                     )""",
                (fields_patch, row["intake_id"]),
            )
            recovered += 1
    return {"scanned": scanned, "invoice_numbers_recovered": recovered}

                                  THEN (f->>'vat_amount_candidate')::numeric END,
                             0
                         )
                     ) AS total_amount,
                     q.uploaded_at::date AS record_date
                   FROM public.AP_UPLOAD_INTAKE_QUEUE q
                   CROSS JOIN LATERAL (SELECT COALESCE(q.extraction_result->'fields','{}'::jsonb) AS f) x
                   LEFT JOIN public.AP_INVOICE_TOTAL_AMT t ON t.intake_id=q.intake_id
                   LEFT JOIN (
                       SELECT intake_id, SUM(COALESCE(vat_amount,0)) AS vat_amount
                       FROM public.AP_INPUT_VAT GROUP BY intake_id
                   ) v ON v.intake_id=q.intake_id
                   WHERE q.processing_status='PENDING_REVIEW'
               ), filtered_pending AS (
                   SELECT * FROM pending_docs
                   WHERE (%s='all') OR
                         (%s='month' AND date_trunc('month',record_date)=date_trunc('month',CURRENT_DATE)) OR
                         (%s='quarter' AND date_trunc('quarter',record_date)=date_trunc('quarter',CURRENT_DATE)) OR
                         (%s='year' AND date_trunc('year',record_date)=date_trunc('year',CURRENT_DATE)) OR
                         (%s='custom' AND (%s::date IS NULL OR record_date >= %s::date)
                                        AND (%s::date IS NULL OR record_date <= %s::date))
               )
               SELECT
                 COALESCE(SUM(ABS(net_amount)) FILTER (WHERE document_type<>'TAX_CREDIT_NOTE'),0) AS pending_purchase_net,
                 COALESCE(SUM(ABS(vat_amount)) FILTER (WHERE document_type<>'TAX_CREDIT_NOTE'),0) AS pending_invoice_vat,
                 COALESCE(SUM(ABS(total_amount)) FILTER (WHERE document_type<>'TAX_CREDIT_NOTE'),0) AS pending_purchase_total,
                 COALESCE(SUM(ABS(net_amount)) FILTER (WHERE document_type='TAX_CREDIT_NOTE'),0) AS pending_return_net,
                 COALESCE(SUM(ABS(vat_amount)) FILTER (WHERE document_type='TAX_CREDIT_NOTE'),0) AS pending_return_vat,
                 COALESCE(SUM(ABS(total_amount)) FILTER (WHERE document_type='TAX_CREDIT_NOTE'),0) AS pending_return_total
               FROM filtered_pending""",
            (period, period, period, period, period,
             date_from, date_from, date_to, date_to),
        ).fetchone()

        # Include current pending-review OCR intake alongside approved AP invoices
        # in the VAT and Purchases-vs-Returns charts. This prevents a dashboard
        # containing only pending invoices from incorrectly displaying "No data".
        # Keep the two invoice states separately available to the dashboard.
        # invoice_vat is the approved/processed amount from AP_INVOICE_SUMMARY.
        values["approved_input_vat"] = float(values["invoice_vat"] or 0)
        values["pending_input_vat"] = float(pending_totals["pending_invoice_vat"] or 0)
        values["invoice_vat"] = values["approved_input_vat"] + values["pending_input_vat"]
        values["return_vat"] += float(pending_totals["pending_return_vat"] or 0)
        values["purchase_net"] += float(pending_totals["pending_purchase_net"] or 0)
        values["return_net"] += float(pending_totals["pending_return_net"] or 0)
        values["purchase_total"] += float(pending_totals["pending_purchase_total"] or 0)
        values["return_total"] += float(pending_totals["pending_return_total"] or 0)
        values["all_purchase_total"] = values["purchase_total"] + float(pending_totals["pending_purchase_total"] or 0)
        values["all_return_total"] = values["return_total"] + float(pending_totals["pending_return_total"] or 0)
        values["all_net_ap"] = values["all_purchase_total"] - values["all_return_total"]

        # Approval status is a current-state distribution, not an event count.
        # Undo Approval requeues the same intake as PENDING_REVIEW; DISTINCT ON
        # with priority prevents that invoice also being counted as REVERSED.
        status_rows = conn.execute(
            """WITH status_rows AS (
                   SELECT q.intake_id::text AS record_key, 'PENDING'::text AS status,
                          q.uploaded_at::date AS record_date, 1 AS priority
                   FROM public.AP_UPLOAD_INTAKE_QUEUE q
                   WHERE q.processing_status='PENDING_REVIEW'
                   UNION ALL
                   SELECT COALESCE(NULLIF(a.event_details->>'intake_id',''),s.invoice_id::text) AS record_key,
                          'APPROVED'::text AS status,
                          COALESCE(s.invoice_date,s.uploaded_at::date) AS record_date, 2 AS priority
                   FROM public.AP_INVOICE_SUMMARY s
                   LEFT JOIN LATERAL (
                       SELECT event_details FROM public.AP_INVOICE_AUDIT_LOG
                       WHERE invoice_id=s.invoice_id AND event_type='INVOICE_APPROVED_AND_SAVED'
                       ORDER BY created_at DESC LIMIT 1
                   ) a ON TRUE
                   WHERE s.approval_status='APPROVED'
                     AND COALESCE(s.deleted_flag,'N')<>'X'
                     AND NOT COALESCE(s.is_duplicate,FALSE)
                     AND NOT COALESCE(s.is_rejected,FALSE)
                     AND COALESCE(s.is_archived,FALSE)=FALSE
                   UNION ALL
                   SELECT COALESCE(NULLIF(r.event_details->>'intake_id',''),s.invoice_id::text) AS record_key,
                          'REVERSED'::text AS status,
                          COALESCE(s.invoice_date,s.uploaded_at::date) AS record_date, 3 AS priority
                   FROM public.AP_INVOICE_SUMMARY s
                   LEFT JOIN LATERAL (
                       SELECT event_details FROM public.AP_INVOICE_AUDIT_LOG
                       WHERE invoice_id=s.invoice_id AND event_type='APPROVAL_REVERSED'
                       ORDER BY created_at DESC LIMIT 1
                   ) r ON TRUE
                   WHERE s.approval_status='REVERSED'
                     AND NOT COALESCE(s.is_duplicate,FALSE)
                     AND NOT COALESCE(s.is_rejected,FALSE)
               ), current_status AS (
                   SELECT DISTINCT ON (record_key) record_key,status,record_date
                   FROM status_rows
                   ORDER BY record_key,priority
               ), filtered_status AS (
                   SELECT * FROM current_status
                   WHERE (%s='all') OR
                         (%s='month' AND date_trunc('month',record_date)=date_trunc('month',CURRENT_DATE)) OR
                         (%s='quarter' AND date_trunc('quarter',record_date)=date_trunc('quarter',CURRENT_DATE)) OR
                         (%s='year' AND date_trunc('year',record_date)=date_trunc('year',CURRENT_DATE)) OR
                         (%s='custom' AND (%s::date IS NULL OR record_date >= %s::date)
                                        AND (%s::date IS NULL OR record_date <= %s::date))
               )
               SELECT COUNT(*) FILTER (WHERE status='PENDING') AS pending,
                      COUNT(*) FILTER (WHERE status='APPROVED') AS approved,
                      COUNT(*) FILTER (WHERE status='REVERSED') AS reversed
               FROM filtered_status""",
            (period, period, period, period, period, date_from, date_from, date_to, date_to),
        ).fetchone()
        values["status_counts"] = {key: int(status_rows[key] or 0) for key in ("pending", "approved", "reversed")}

        # Build the monthly spend series inside the same selected window. The
        # bars show approved purchases less approved returns, by invoice date.
        monthly_rows = conn.execute(
            """WITH docs AS (
                   SELECT COALESCE(s.invoice_date,s.uploaded_at::date) AS record_date,
                          CASE WHEN COALESCE(a.event_details->>'document_type','TAX_INVOICE')='TAX_CREDIT_NOTE'
                                    THEN -CASE WHEN COALESCE(li.item_count,0)>0 THEN li.return_total
                                               ELSE ABS(COALESCE(s.total_amount,0)) END
                               ELSE COALESCE(s.total_amount,0) END AS net_total
                   FROM public.AP_INVOICE_SUMMARY s
                   LEFT JOIN LATERAL (
                        SELECT COUNT(*) AS item_count,
                               ABS(COALESCE(SUM(COALESCE(i.line_total,0)),0)) AS return_total
                        FROM public.AP_INVOICE_ITEMS i WHERE i.invoice_id=s.invoice_id
                    ) li ON TRUE
                    LEFT JOIN LATERAL (
                       SELECT event_details FROM public.AP_INVOICE_AUDIT_LOG
                       WHERE invoice_id=s.invoice_id AND event_type='INVOICE_APPROVED_AND_SAVED'
                       ORDER BY created_at DESC LIMIT 1
                    ) a ON TRUE
                   WHERE COALESCE(s.deleted_flag,'N')<>'X'
                     AND NOT COALESCE(s.is_duplicate,FALSE)
                     AND NOT COALESCE(s.is_rejected,FALSE)
                     AND COALESCE(s.is_archived,FALSE)=FALSE
                     AND COALESCE(s.is_verified,FALSE)=TRUE
                     AND s.processing_status='PROCESSED'
               ), bounds AS (
                   SELECT
                     CASE WHEN %s='month' THEN date_trunc('month',CURRENT_DATE)::date
                          WHEN %s='quarter' THEN date_trunc('quarter',CURRENT_DATE)::date
                          WHEN %s='year' THEN date_trunc('year',CURRENT_DATE)::date
                          WHEN %s='custom' THEN COALESCE(%s::date,MIN(record_date))
                          ELSE MIN(record_date) END AS start_date,
                     CASE WHEN %s='custom' THEN COALESCE(%s::date,CURRENT_DATE)
                          ELSE CURRENT_DATE END AS end_date
                   FROM docs
               ), months AS (
                   SELECT generate_series(
                       date_trunc('month',COALESCE(start_date,CURRENT_DATE)),
                       date_trunc('month',COALESCE(end_date,CURRENT_DATE)),
                       INTERVAL '1 month'
                   ) AS month_start
                   FROM bounds
                   WHERE COALESCE(start_date,CURRENT_DATE)<=COALESCE(end_date,CURRENT_DATE)
               ), monthly_docs AS (
                   SELECT date_trunc('month',d.record_date) AS month_start,
                          SUM(d.net_total) AS amount
                   FROM docs d CROSS JOIN bounds b
                   WHERE d.record_date>=COALESCE(b.start_date,CURRENT_DATE)
                     AND d.record_date<=COALESCE(b.end_date,CURRENT_DATE)
                   GROUP BY 1
               )
               SELECT to_char(m.month_start,'Mon YYYY') AS label,
                      COALESCE(d.amount,0) AS amount
               FROM months m LEFT JOIN monthly_docs d USING(month_start)
               ORDER BY m.month_start""",
            (period, period, period, period, date_from, period, date_to),
        ).fetchall()
        values["monthly_spend"] = [{"label": r["label"], "amount": float(r["amount"] or 0)} for r in monthly_rows]
        return values

def recover_missing_credit_note_references() -> dict[str, int]:
    """Recover credit-note classification/reference from the already-saved TXT.

    Only an explicit Tax Credit Note marker plus a matching credit-note number
    permits changing the audit classification. Financial rows are never updated.
    """
    scanned = 0
    classified = 0
    references_recovered = 0
    with get_connection() as conn:
        rows = conn.execute(
            """SELECT s.invoice_id, s.invoice_number,
                      latest.event_details->>'document_type' AS document_type,
                      q.extracted_text
               FROM public.AP_INVOICE_SUMMARY s
               JOIN LATERAL (
                   SELECT a.event_details
                   FROM public.AP_INVOICE_AUDIT_LOG a
                   WHERE a.invoice_id=s.invoice_id
                     AND a.event_type='INVOICE_APPROVED_AND_SAVED'
                   ORDER BY a.created_at DESC LIMIT 1
               ) latest ON TRUE
               JOIN public.AP_UPLOAD_INTAKE_QUEUE q
                 ON q.intake_id::text=latest.event_details->>'intake_id'
               WHERE COALESCE(s.deleted_flag,'N')<>'X'
                 AND q.extracted_text ILIKE '%CREDIT NOTE%'
                 AND (
                     COALESCE(latest.event_details->>'document_type','')<>'TAX_CREDIT_NOTE'
                     OR NULLIF(BTRIM(latest.event_details->>'additional_reference_number'),'') IS NULL
                 )
               ORDER BY s.uploaded_at DESC"""
        ).fetchall()
        for row in rows:
            scanned += 1
            text_value = str(row.get("extracted_text") or "")
            if not re.search(r"TAX\s+CREDIT\s+NOTE|CREDIT\s+NOTE|CREDIT\s+MEMO", text_value, re.I):
                continue

            # Carrefour's TXT layout lists labels first and their colon-prefixed
            # values afterward: credit note number, order date, credit note date,
            # original invoice reference, reason.
            lines = text_value.splitlines()
            label_index = next(
                (idx for idx, line in enumerate(lines)
                 if re.search(r"Tax\s+Credit\s+Note\s+No\.?", line, re.I)),
                None
            )
            values = []
            if label_index is not None:
                for candidate_line in lines[label_index + 1:label_index + 18]:
                    match = re.fullmatch(r"\s*[:：]\s*(.*?)\s*", candidate_line)
                    if match and match.group(1):
                        values.append(match.group(1).strip())
                        if len(values) >= 5:
                            break

            credit_note_number = re.sub(r"[^A-Za-z0-9]", "", values[0]) if len(values) >= 1 else ""
            reference = re.sub(r"[^A-Za-z0-9]", "", values[3]) if len(values) >= 4 else ""
            registered_number = re.sub(r"[^A-Za-z0-9]", "", str(row.get("invoice_number") or ""))

            # Do not reclassify a different invoice merely because its TXT contains
            # credit-note wording. Require the extracted credit-note number to match.
            if not credit_note_number or not registered_number or credit_note_number != registered_number:
                continue

            updates = {}
            if str(row.get("document_type") or "").upper() != "TAX_CREDIT_NOTE":
                updates["document_type"] = "TAX_CREDIT_NOTE"
            if reference and len(reference) >= 6:
                updates["additional_reference_number"] = reference
            if not updates:
                continue

            conn.execute(
                """UPDATE public.AP_INVOICE_AUDIT_LOG
                   SET event_details=COALESCE(event_details,'{}'::jsonb) || %s::jsonb
                   WHERE invoice_id=%s
                     AND event_type='INVOICE_APPROVED_AND_SAVED'
                     AND created_at=(
                         SELECT MAX(a2.created_at)
                         FROM public.AP_INVOICE_AUDIT_LOG a2
                         WHERE a2.invoice_id=%s
                           AND a2.event_type='INVOICE_APPROVED_AND_SAVED'
                     )""",
                (json.dumps(updates), row["invoice_id"], row["invoice_id"]),
            )
            if "document_type" in updates:
                classified += 1
            if "additional_reference_number" in updates:
                references_recovered += 1
    return {
        "scanned": scanned,
        "classified_as_credit_note": classified,
        "references_recovered": references_recovered,
    }


def recover_missing_pending_credit_note_numbers() -> dict[str, int]:
    """Fill a missing pending credit-note number from its saved TXT only.

    This updates only AP_UPLOAD_INTAKE_QUEUE.extraction_result.fields for a pending
    intake. It never changes AP_INVOICE_SUMMARY, financial values, or invoice status.
    """
    scanned = 0
    recovered = 0
    with get_connection() as conn:
        rows = conn.execute(
            """SELECT intake_id, extracted_text, extraction_result
               FROM public.AP_UPLOAD_INTAKE_QUEUE
               WHERE processing_status NOT IN ('CLEARED','DELETED','COMPLETED')
                 AND extracted_text ILIKE '%TAX CREDIT NOTE%'
                 AND (
                     NULLIF(BTRIM(extraction_result->'fields'->>'invoice_number_candidate'),'') IS NULL
                     OR extraction_result->'fields'->>'invoice_number_candidate'='Invoice number pending'
                 )
               ORDER BY uploaded_at DESC"""
        ).fetchall()
        for row in rows:
            scanned += 1
            text_value = str(row.get("extracted_text") or "")
            lines = text_value.splitlines()
            credit_note_number = None
            for label_index, label_line in enumerate(lines):
                if re.fullmatch(r"\s*Tax\s+Credit\s+Note\s+No\.?\s*", label_line, re.I):
                    values = []
                    for value_line in lines[label_index + 1:label_index + 18]:
                        value_match = re.fullmatch(r"\s*[:：]\s*(.*?)\s*", value_line)
                        if value_match and value_match.group(1):
                            values.append(value_match.group(1).strip())
                            if len(values) >= 5:
                                break
                    if values:
                        candidate = re.sub(r"[^A-Za-z0-9]", "", values[0])
                        if candidate.isdigit() and len(candidate) >= 6:
                            credit_note_number = candidate
                    break
            if not credit_note_number:
                continue
            fields_patch = json.dumps({
                "invoice_number_candidate": credit_note_number,
                "document_type_candidate": "TAX_CREDIT_NOTE",
            })
            conn.execute(
                """UPDATE public.AP_UPLOAD_INTAKE_QUEUE
                   SET extraction_result=jsonb_set(
                       COALESCE(extraction_result,'{}'::jsonb),
                       '{fields}',
                       COALESCE(extraction_result->'fields','{}'::jsonb) || %s::jsonb,
                       TRUE
                   ),
                   updated_at=NOW()
                   WHERE intake_id=%s
                     AND processing_status NOT IN ('CLEARED','DELETED','COMPLETED')
                     AND (
                         NULLIF(BTRIM(extraction_result->'fields'->>'invoice_number_candidate'),'') IS NULL
                         OR extraction_result->'fields'->>'invoice_number_candidate'='Invoice number pending'
                     )""",
                (fields_patch, row["intake_id"]),
            )
            recovered += 1
    return {"scanned": scanned, "invoice_numbers_recovered": recovered}
