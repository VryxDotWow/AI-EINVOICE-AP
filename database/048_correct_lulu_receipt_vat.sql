-- Build 048: guarded correction for the already-registered Lulu receipt.
-- Run in pgAdmin Query Tool against vryx_einvoice_ap.
-- This changes only the one matching receipt if its current values match
-- the screenshot (gross 9.75, incorrect VAT 57.00).
BEGIN;

DO $$
DECLARE
    matched_count integer;
    changed_count integer;
BEGIN
    SELECT COUNT(*) INTO matched_count
    FROM public.AP_INVOICE_SUMMARY
    WHERE invoice_number = '241426'
      AND invoice_date = DATE '2026-11-14'
      AND lower(coalesce(supplier_name, '')) LIKE '%lulu hypermarket%'
      AND round(total_amount::numeric, 2) = 9.75
      AND round(vat_amount::numeric, 2) = 57.00
      AND COALESCE(deleted_flag, 'N') <> 'X';

    IF matched_count = 0 THEN
        RAISE EXCEPTION 'No exact Lulu receipt row found with VAT 57.00 and gross 9.75. No row changed.';
    ELSIF matched_count > 1 THEN
        RAISE EXCEPTION 'More than one matching Lulu receipt row found. No row changed.';
    END IF;

    UPDATE public.AP_INVOICE_SUMMARY
    SET subtotal = 9.29,
        vat_amount = 0.46,
        total_amount = 9.75
    WHERE invoice_number = '241426'
      AND invoice_date = DATE '2026-11-14'
      AND lower(coalesce(supplier_name, '')) LIKE '%lulu hypermarket%'
      AND round(total_amount::numeric, 2) = 9.75
      AND round(vat_amount::numeric, 2) = 57.00
      AND COALESCE(deleted_flag, 'N') <> 'X';

    GET DIAGNOSTICS changed_count = ROW_COUNT;
    IF changed_count <> 1 THEN
        RAISE EXCEPTION 'Expected to update exactly one row; updated %.', changed_count;
    END IF;
END $$;

-- Verify the corrected row before committing.
SELECT supplier_name, invoice_number, invoice_date, subtotal, vat_amount, total_amount
FROM public.AP_INVOICE_SUMMARY
WHERE invoice_number = '241426'
  AND invoice_date = DATE '2026-11-14'
  AND lower(coalesce(supplier_name, '')) LIKE '%lulu hypermarket%'
  AND COALESCE(deleted_flag, 'N') <> 'X';

COMMIT;
