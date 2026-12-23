-- Persist explicit payment method wording and its configured category.
ALTER TABLE public.AP_INVOICE_SUMMARY
    ADD COLUMN IF NOT EXISTS payment_method_text VARCHAR(80),
    ADD COLUMN IF NOT EXISTS payment_category VARCHAR(40) NOT NULL DEFAULT 'UNKNOWN';

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'ck_ap_invoice_payment_category'
          AND conrelid = 'public.ap_invoice_summary'::regclass
    ) THEN
        ALTER TABLE public.AP_INVOICE_SUMMARY
            ADD CONSTRAINT ck_ap_invoice_payment_category
            CHECK (payment_category IN ('Cash','Credit Card','Cash in Bank','UNKNOWN'));
    END IF;
END $$;
