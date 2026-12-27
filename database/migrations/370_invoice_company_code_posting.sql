-- SEQ370: restore the company-code fields required by AP journal posting.
-- Additive and idempotent. Preserves existing invoice and journal data.
BEGIN;

ALTER TABLE public.AP_INVOICE_SUMMARY
    ADD COLUMN IF NOT EXISTS company_code INTEGER;

UPDATE public.AP_INVOICE_SUMMARY
SET company_code = 1
WHERE company_code IS NULL OR company_code <= 0;

ALTER TABLE public.AP_INVOICE_SUMMARY
    ALTER COLUMN company_code SET DEFAULT 1,
    ALTER COLUMN company_code SET NOT NULL;

ALTER TABLE public.AP_JOURNAL_HEADERS
    ADD COLUMN IF NOT EXISTS company_code INTEGER;

UPDATE public.AP_JOURNAL_HEADERS
SET company_code = 1
WHERE company_code IS NULL OR company_code <= 0;

ALTER TABLE public.AP_JOURNAL_HEADERS
    ALTER COLUMN company_code SET DEFAULT 1,
    ALTER COLUMN company_code SET NOT NULL;

-- The posting engine uses this single-row table to enforce the active company.
-- Company Code 1 is the existing configured company for this deployment.
CREATE TABLE IF NOT EXISTS public.AP_ACTIVE_COMPANY (
    singleton_id SMALLINT PRIMARY KEY DEFAULT 1 CHECK (singleton_id = 1),
    company_code INTEGER NOT NULL DEFAULT 1 CHECK (company_code > 0),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

INSERT INTO public.AP_ACTIVE_COMPANY (singleton_id, company_code)
VALUES (1, 1)
ON CONFLICT (singleton_id) DO NOTHING;

COMMIT;

-- Verification:
-- SELECT column_name, data_type, column_default, is_nullable
-- FROM information_schema.columns
-- WHERE table_schema='public'
--   AND table_name IN ('ap_invoice_summary','ap_journal_headers')
--   AND column_name='company_code'
-- ORDER BY table_name;
-- SELECT * FROM public.AP_ACTIVE_COMPANY;
