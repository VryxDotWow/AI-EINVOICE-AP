-- VRYX E-INVOICE AP V4 — SEQUENCE 132 DASHBOARD SQL DIAGNOSTIC
-- Database: connect to the SAME PostgreSQL database used by VRYX AP.
-- IMPORTANT: READ-ONLY. SELECT statements only. No INSERT / UPDATE / DELETE / ALTER.
-- Run this script in pgAdmin Query Tool. Execute the whole script or each section separately.

-- SECTION 1 — Confirm database and confirm the columns used by the dashboard.
SELECT current_database() AS connected_database,
       current_user AS connected_user,
       NOW() AS checked_at;

SELECT column_name, data_type
FROM information_schema.columns
WHERE table_schema = 'public'
  AND table_name = 'ap_invoice_summary'
ORDER BY ordinal_position;

-- SECTION 2 — Show the same registered invoice rows used by Recent Invoices.
-- This lets us compare the five visible rows with the source records.
SELECT
    invoice_id,
    original_filename,
    supplier_name,
    invoice_number,
    invoice_date,
    uploaded_at,
    processing_status,
    is_verified,
    subtotal,
    vat_amount,
    total_amount,
    line_items_total,
    deleted_flag,
    is_duplicate,
    is_rejected,
    is_archived
FROM public.AP_INVOICE_SUMMARY
WHERE COALESCE(deleted_flag, 'N') <> 'X'
ORDER BY uploaded_at DESC
LIMIT 50;

-- SECTION 3 — VAT Status counts and amount/returns totals.
-- Deleted rows are excluded.
-- Duplicate/rejected rows are excluded from financial totals.
-- Duplicate rows are shown separately in the VAT chart count.
WITH active AS (
    SELECT
        COALESCE(vat_amount, 0) AS vat_amount,
        COALESCE(total_amount, 0) AS total_amount,
        COALESCE(is_duplicate, FALSE) AS is_duplicate,
        COALESCE(is_rejected, FALSE) AS is_rejected
    FROM public.AP_INVOICE_SUMMARY
    WHERE COALESCE(deleted_flag, 'N') <> 'X'
),
eligible AS (
    SELECT *
    FROM active
    WHERE NOT is_duplicate
      AND NOT is_rejected
)
SELECT
    (SELECT COUNT(*) FROM active) AS all_active_documents,
    (SELECT COUNT(*) FROM eligible) AS eligible_financial_documents,
    (SELECT COUNT(*) FROM active
      WHERE NOT is_duplicate AND vat_amount > 0) AS vat_recorded,
    (SELECT COUNT(*) FROM active
      WHERE NOT is_duplicate AND vat_amount <= 0) AS no_vat,
    (SELECT COUNT(*) FROM active
      WHERE is_duplicate) AS duplicates,
    (SELECT COALESCE(SUM(total_amount) FILTER (WHERE total_amount > 0), 0)
       FROM eligible) AS total_positive_invoice_amount,
    (SELECT COALESCE(ABS(SUM(total_amount) FILTER (WHERE total_amount < 0)), 0)
       FROM eligible) AS total_returns,
    (SELECT COUNT(*) FILTER (WHERE total_amount > 0) FROM eligible) AS positive_invoice_count,
    (SELECT COUNT(*) FILTER (WHERE total_amount < 0) FROM eligible) AS return_document_count;

-- SECTION 4 — Six-month monthly AP spend series for the bar chart.
-- Uses invoice_date when present, otherwise uploaded_at date.
-- Does not assume a transaction_date column exists.
WITH months AS (
    SELECT generate_series(
        date_trunc('month', CURRENT_DATE) - INTERVAL '5 months',
        date_trunc('month', CURRENT_DATE),
        INTERVAL '1 month'
    ) AS month_start
),
monthly AS (
    SELECT
        date_trunc('month', COALESCE(invoice_date, uploaded_at::date)) AS month_start,
        SUM(total_amount) AS amount,
        COUNT(*) AS invoice_count
    FROM public.AP_INVOICE_SUMMARY
    WHERE COALESCE(deleted_flag, 'N') <> 'X'
      AND NOT COALESCE(is_duplicate, FALSE)
      AND NOT COALESCE(is_rejected, FALSE)
      AND COALESCE(total_amount, 0) > 0
      AND COALESCE(invoice_date, uploaded_at::date) >=
          (date_trunc('month', CURRENT_DATE) - INTERVAL '5 months')::date
      AND COALESCE(invoice_date, uploaded_at::date) <
          (date_trunc('month', CURRENT_DATE) + INTERVAL '1 month')::date
    GROUP BY 1
)
SELECT
    to_char(months.month_start, 'Mon YYYY') AS month,
    COALESCE(monthly.amount, 0) AS ap_spend_aed,
    COALESCE(monthly.invoice_count, 0) AS invoice_count
FROM months
LEFT JOIN monthly USING (month_start)
ORDER BY months.month_start;

-- SECTION 5 — Reconcile net + VAT against invoice total for registered invoices.
-- Differences are reported only; this script does not correct or rewrite source values.
SELECT
    COUNT(*) AS active_record_count,
    COALESCE(SUM(subtotal) FILTER (
        WHERE NOT COALESCE(is_duplicate, FALSE)
          AND NOT COALESCE(is_rejected, FALSE)
    ), 0) AS sum_subtotal,
    COALESCE(SUM(vat_amount) FILTER (
        WHERE NOT COALESCE(is_duplicate, FALSE)
          AND NOT COALESCE(is_rejected, FALSE)
    ), 0) AS sum_vat,
    COALESCE(SUM(total_amount) FILTER (
        WHERE NOT COALESCE(is_duplicate, FALSE)
          AND NOT COALESCE(is_rejected, FALSE)
    ), 0) AS sum_invoice_total,
    COALESCE(SUM(subtotal + vat_amount - total_amount) FILTER (
        WHERE NOT COALESCE(is_duplicate, FALSE)
          AND NOT COALESCE(is_rejected, FALSE)
    ), 0) AS net_vat_total_difference
FROM public.AP_INVOICE_SUMMARY
WHERE COALESCE(deleted_flag, 'N') <> 'X';

-- SECTION 6 — Pending OCR intake totals (if these tables exist in this V4 database).
-- Run this section separately if your database has AP_UPLOAD_INTAKE_QUEUE,
-- AP_INVOICE_TOTAL_AMT and AP_INPUT_VAT.
SELECT
    q.intake_id,
    q.original_filename,
    q.processing_status,
    q.updated_at,
    q.extraction_result #>> '{fields,net_amount_candidate}' AS ocr_net_candidate,
    q.extraction_result #>> '{fields,vat_amount_candidate}' AS ocr_vat_candidate,
    q.extraction_result #>> '{fields,total_amount_candidate}' AS ocr_total_candidate,
    t.net_amount AS saved_net_amount,
    t.vat_amount AS saved_vat_amount,
    t.total_amount AS saved_total_amount,
    COALESCE(v.vat_amount_sum, 0) AS saved_input_vat_sum
FROM public.AP_UPLOAD_INTAKE_QUEUE q
LEFT JOIN public.AP_INVOICE_TOTAL_AMT t ON t.intake_id = q.intake_id
LEFT JOIN (
    SELECT intake_id, SUM(COALESCE(vat_amount, 0)) AS vat_amount_sum
    FROM public.AP_INPUT_VAT
    GROUP BY intake_id
) v ON v.intake_id = q.intake_id
WHERE q.processing_status = 'PENDING_REVIEW'
ORDER BY q.updated_at DESC;

-- END — This diagnostic script has made no database changes.
