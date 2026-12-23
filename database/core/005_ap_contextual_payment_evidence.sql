-- Additive, idempotent payment evidence fields. Existing invoice rows are preserved.
ALTER TABLE public.AP_INVOICE_SUMMARY
    ADD COLUMN IF NOT EXISTS payment_method_text VARCHAR(80),
    ADD COLUMN IF NOT EXISTS payment_category VARCHAR(40) NOT NULL DEFAULT 'UNKNOWN',
    ADD COLUMN IF NOT EXISTS payment_status VARCHAR(30) NOT NULL DEFAULT 'NOT_VERIFIED',
    ADD COLUMN IF NOT EXISTS cash_tendered NUMERIC(14,2),
    ADD COLUMN IF NOT EXISTS change_returned NUMERIC(14,2),
    ADD COLUMN IF NOT EXISTS payment_evidence_text TEXT,
    ADD COLUMN IF NOT EXISTS payment_reasoning TEXT,
    ADD COLUMN IF NOT EXISTS payment_review_required BOOLEAN NOT NULL DEFAULT FALSE;
