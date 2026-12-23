-- Sequence 288: repair the payment classification and supplier aging evidence workflow.
-- Additive/idempotent only. Does not alter invoice amounts, posted journals, or existing evidence.
ALTER TABLE public.AP_INVOICE_SUMMARY
    ADD COLUMN IF NOT EXISTS payment_method_text VARCHAR(80),
    ADD COLUMN IF NOT EXISTS payment_category VARCHAR(40) NOT NULL DEFAULT 'UNKNOWN',
    ADD COLUMN IF NOT EXISTS payment_method VARCHAR(30) NOT NULL DEFAULT 'UNKNOWN',
    ADD COLUMN IF NOT EXISTS payment_status VARCHAR(30) NOT NULL DEFAULT 'NOT_VERIFIED',
    ADD COLUMN IF NOT EXISTS payment_evidence_text TEXT,
    ADD COLUMN IF NOT EXISTS payment_review_required BOOLEAN NOT NULL DEFAULT FALSE;

DO $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname='ck_ap_invoice_payment_category'
          AND conrelid='public.ap_invoice_summary'::regclass
    ) THEN
        ALTER TABLE public.AP_INVOICE_SUMMARY
            DROP CONSTRAINT ck_ap_invoice_payment_category;
    END IF;
    ALTER TABLE public.AP_INVOICE_SUMMARY
        ADD CONSTRAINT ck_ap_invoice_payment_category
        CHECK (payment_category IN
            ('Cash','Debit Card','Credit Card','Cash in Bank','Check','Others','UNKNOWN'));
EXCEPTION
    WHEN duplicate_object THEN NULL;
END $$;

CREATE INDEX IF NOT EXISTS idx_ap_invoice_payment_evidence
    ON public.AP_INVOICE_SUMMARY(payment_status, payment_category);

CREATE TABLE IF NOT EXISTS public.AP_SUPPLIER_AGING_DETAILS (
    aging_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    invoice_id UUID NOT NULL UNIQUE
        REFERENCES public.AP_INVOICE_SUMMARY(invoice_id) ON DELETE RESTRICT,
    due_date DATE NOT NULL,
    outstanding_amount NUMERIC(18,2) NOT NULL CHECK (outstanding_amount >= 0),
    evidence_note TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_ap_supplier_aging_due_date
    ON public.AP_SUPPLIER_AGING_DETAILS(due_date);

CREATE INDEX IF NOT EXISTS idx_ap_supplier_aging_outstanding
    ON public.AP_SUPPLIER_AGING_DETAILS(outstanding_amount)
    WHERE outstanding_amount > 0;
