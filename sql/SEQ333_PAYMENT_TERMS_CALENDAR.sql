-- SEQ333: additive payment terms and calendar support.
-- Run only after a verified PostgreSQL backup. Does not delete or rewrite invoices.
BEGIN;
CREATE TABLE IF NOT EXISTS public.AP_INVOICE_PAYMENT_TERMS (
    invoice_id UUID PRIMARY KEY REFERENCES public.AP_INVOICE_SUMMARY(invoice_id) ON DELETE CASCADE,
    payment_terms_text TEXT,
    discount_rate NUMERIC(9,6),
    discount_days INTEGER,
    net_days INTEGER,
    payment_term_start_date DATE,
    discount_expiry_date DATE,
    final_due_date DATE,
    discount_amount NUMERIC(18,2),
    discount_vat_adjustment NUMERIC(18,2),
    potential_net_settlement NUMERIC(18,2),
    discount_status VARCHAR(24) NOT NULL DEFAULT 'PENDING_REVIEW'
      CHECK (discount_status IN ('PENDING_REVIEW','AVAILABLE','EXPIRED','TAKEN','NOT_APPLICABLE')),
    actual_discount_taken NUMERIC(18,2),
    supplier_credit_note_ref TEXT,
    payment_method TEXT,
    terms_source VARCHAR(24) NOT NULL DEFAULT 'MANUAL'
      CHECK (terms_source IN ('OCR','MANUAL','MIGRATED')),
    terms_confirmed BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CHECK (discount_rate IS NULL OR (discount_rate >= 0 AND discount_rate <= 1)),
    CHECK (discount_days IS NULL OR (discount_days BETWEEN 1 AND 365)),
    CHECK (net_days IS NULL OR (net_days BETWEEN 0 AND 365)),
    CHECK (discount_amount IS NULL OR discount_amount >= 0),
    CHECK (discount_vat_adjustment IS NULL OR discount_vat_adjustment >= 0)
);
CREATE INDEX IF NOT EXISTS idx_ap_payment_terms_due_date
  ON public.AP_INVOICE_PAYMENT_TERMS(final_due_date) WHERE final_due_date IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_ap_payment_terms_discount_expiry
  ON public.AP_INVOICE_PAYMENT_TERMS(discount_expiry_date) WHERE discount_expiry_date IS NOT NULL;
COMMIT;
