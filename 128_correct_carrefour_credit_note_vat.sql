-- Sequence 128: narrowly correct the VAT split on the identified Carrefour credit note.
-- This changes exactly one existing record; it does not change total_amount or invoice identity.
BEGIN;
DO $$
DECLARE
    affected integer;
BEGIN
    UPDATE public.AP_INVOICE_SUMMARY
       SET subtotal = -31.43,
           vat_amount = -1.57
     WHERE invoice_number = '6006280000062605251539'
       AND supplier_name = 'Majid Al Futtaim Hypermarkets LLC'
       AND total_amount = -33.00
       AND COALESCE(deleted_flag, 'N') <> 'X';

    GET DIAGNOSTICS affected = ROW_COUNT;
    IF affected <> 1 THEN
        RAISE EXCEPTION 'Expected exactly 1 Carrefour credit note row; updated % rows. Transaction rolled back.', affected;
    END IF;
END $$;
COMMIT;
