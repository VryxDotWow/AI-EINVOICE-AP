-- SEQ333 read-only verification. Run after SEQ333_PAYMENT_TERMS_CALENDAR.sql.
SELECT table_name
FROM information_schema.tables
WHERE table_schema='public' AND table_name='ap_invoice_payment_terms';
SELECT column_name, data_type, is_nullable
FROM information_schema.columns
WHERE table_schema='public' AND table_name='ap_invoice_payment_terms'
ORDER BY ordinal_position;
SELECT COUNT(*) AS existing_invoice_count
FROM public.AP_INVOICE_SUMMARY
WHERE COALESCE(deleted_flag,'N') <> 'X';
SELECT COUNT(*) AS payment_terms_rows
FROM public.AP_INVOICE_PAYMENT_TERMS;
-- The migration intentionally does not backfill, delete, purge, or alter posted invoices.
