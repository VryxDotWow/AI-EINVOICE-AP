-- Persistent accounting extraction tables. These are review-stage records only;
-- they do not approve, post, or finalize an AP invoice.
CREATE TABLE IF NOT EXISTS public.AP_INVOICE_TOTAL_AMT (
    intake_id UUID PRIMARY KEY REFERENCES public.AP_UPLOAD_INTAKE_QUEUE(intake_id) ON DELETE CASCADE,
    batch_id TEXT,
    invoice_number VARCHAR(160),
    supplier_name TEXT,
    supplier_trn VARCHAR(32),
    invoice_date DATE,
    month SMALLINT CHECK (month BETWEEN 1 AND 12),
    year SMALLINT CHECK (year BETWEEN 1900 AND 9999),
    original_filename TEXT NOT NULL,
    currency CHAR(3) NOT NULL DEFAULT 'AED',
    net_amount NUMERIC(18,2),
    vat_amount NUMERIC(18,2),
    total_amount NUMERIC(18,2),
    extraction_status VARCHAR(40) NOT NULL DEFAULT 'EXTRACTED_PENDING_REVIEW',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_ap_invoice_total_batch ON public.AP_INVOICE_TOTAL_AMT(batch_id);
CREATE INDEX IF NOT EXISTS idx_ap_invoice_total_month_year ON public.AP_INVOICE_TOTAL_AMT(year, month);
CREATE INDEX IF NOT EXISTS idx_ap_invoice_total_invoice_no ON public.AP_INVOICE_TOTAL_AMT(invoice_number);

CREATE TABLE IF NOT EXISTS public.AP_INPUT_VAT (
    input_vat_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    intake_id UUID NOT NULL REFERENCES public.AP_UPLOAD_INTAKE_QUEUE(intake_id) ON DELETE CASCADE,
    batch_id TEXT,
    invoice_number VARCHAR(160),
    supplier_name TEXT,
    supplier_trn VARCHAR(32),
    invoice_date DATE,
    month SMALLINT CHECK (month BETWEEN 1 AND 12),
    year SMALLINT CHECK (year BETWEEN 1900 AND 9999),
    original_filename TEXT NOT NULL,
    currency CHAR(3) NOT NULL DEFAULT 'AED',
    taxable_amount NUMERIC(18,2),
    vat_rate_percent NUMERIC(8,4) NOT NULL DEFAULT 0,
    vat_amount NUMERIC(18,2),
    total_amount NUMERIC(18,2),
    extraction_status VARCHAR(40) NOT NULL DEFAULT 'EXTRACTED_PENDING_REVIEW',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_ap_input_vat_intake_rate UNIQUE (intake_id, vat_rate_percent)
);
CREATE INDEX IF NOT EXISTS idx_ap_input_vat_batch ON public.AP_INPUT_VAT(batch_id);
CREATE INDEX IF NOT EXISTS idx_ap_input_vat_month_year ON public.AP_INPUT_VAT(year, month);
CREATE INDEX IF NOT EXISTS idx_ap_input_vat_invoice_no ON public.AP_INPUT_VAT(invoice_number);
CREATE INDEX IF NOT EXISTS idx_ap_input_vat_trn ON public.AP_INPUT_VAT(supplier_trn);
