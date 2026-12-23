-- Sequence 125: repair ONLY the already-visible Carrefour credit-note row.
-- Run once in the same VRYX AP PostgreSQL database after backing up the database.
-- This does not delete or recreate any records.
BEGIN;

UPDATE public.AP_INVOICE_SUMMARY
SET invoice_number = regexp_replace(invoice_number, '\.pdf$', '', 'i'),
    document_type = 'TAX_CREDIT_NOTE',
    original_invoice_reference_number = '6006200104142605251535',
    subtotal = -31.43,
    vat_amount = -1.57,
    total_amount = -33.00
WHERE supplier_name ILIKE 'Majid Al Futtaim Hypermarkets LLC'
  AND invoice_date = DATE '2026-05-25'
  AND invoice_number = '6006280000062605251539.pdf'
  AND COALESCE(total_amount, 0) = 33.00
  AND (vat_amount IS NULL OR vat_amount = 0);

-- Report affected rows in the SQL client. Expected: exactly 1.
COMMIT;
