from __future__ import annotations

from typing import Any
from backend.ap_db import get_connection
from backend.graphs.ap_graph_calculations import calculate_financial_totals, validate_financial_totals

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
        # Sequence 174: the register-level total chart includes approved rows
        # plus only PENDING_REVIEW queue rows. A completed queue row is never
        # added again, because its approved invoice is already in classified.
        # Pending review records are period-filtered by upload date, matching
        # the existing Sequence 174 register-level chart definition. OCR date
        # candidates remain unnormalized until human approval.
        pending_totals = conn.execute(
            """WITH pending_docs AS (
                   SELECT
                     COALESCE(NULLIF(f->>'document_type_candidate',''),'TAX_INVOICE') AS document_type,
                     COALESCE(t.net_amount,
                         CASE WHEN COALESCE(f->>'net_amount_candidate','') ~ '^-?[0-9]+([.][0-9]+)?$'
                              THEN (f->>'net_amount_candidate')::numeric END,
                         GREATEST(COALESCE(t.total_amount,0)-COALESCE(v.vat_amount,t.vat_amount,0),0)
                     ) AS net_amount,
                     COALESCE(v.vat_amount,t.vat_amount,
                         CASE WHEN COALESCE(f->>'vat_amount_candidate','') ~ '^-?[0-9]+([.][0-9]+)?$'
                              THEN (f->>'vat_amount_candidate')::numeric END,
                         0
                     ) AS vat_amount,
                     COALESCE(t.total_amount,
                         CASE
                           WHEN COALESCE(f->>'aed_equivalent_candidate','') ~ '^-?[0-9]+([.][0-9]+)?$'
                             THEN (f->>'aed_equivalent_candidate')::numeric
                           WHEN COALESCE(f->>'currency_candidate','AED') IN ('','AED')
                                AND COALESCE(f->>'total_amount_candidate','') ~ '^-?[0-9]+([.][0-9]+)?$'
                             THEN (f->>'total_amount_candidate')::numeric
                           WHEN COALESCE(f->>'foreign_amount_candidate','') ~ '^-?[0-9]+([.][0-9]+)?$'
                                AND COALESCE(f->>'forex_rate_candidate','') ~ '^[0-9]+([.][0-9]+)?$'
                             THEN (f->>'foreign_amount_candidate')::numeric *
                                  (f->>'forex_rate_candidate')::numeric
                         END,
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
        from backend.graphs.ap_graph_calculations import calculate_financial_totals
        values = calculate_financial_totals(values, dict(pending_totals))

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

