-- VRYX-EINVOICE-AP-V4 additive accounting determinant migration.
-- BACKUP DATABASE FIRST. This script is additive and does not drop or rewrite invoice documents.
ALTER TABLE public.AP_INVOICE_SUMMARY
  ADD COLUMN IF NOT EXISTS pending BOOLEAN NOT NULL DEFAULT TRUE,
  ADD COLUMN IF NOT EXISTS posted BOOLEAN NOT NULL DEFAULT FALSE,
  ADD COLUMN IF NOT EXISTS report VARCHAR(40),
  ADD COLUMN IF NOT EXISTS cashflow VARCHAR(40),
  ADD COLUMN IF NOT EXISTS retained_earnings NUMERIC(18,2);

-- Synchronize the new POSTED determinant with the existing authoritative is_posted flag.
UPDATE public.AP_INVOICE_SUMMARY
SET posted = COALESCE(is_posted,FALSE),
    pending = CASE
      WHEN COALESCE(is_posted,FALSE)=TRUE THEN FALSE
      WHEN processing_status IN ('PENDING_REVIEW','EXCEPTION','UPLOADED','PENDING_EXTRACTION','PROCESSING')
        THEN TRUE
      ELSE FALSE
    END
WHERE posted IS DISTINCT FROM COALESCE(is_posted,FALSE)
   OR pending IS DISTINCT FROM CASE
      WHEN COALESCE(is_posted,FALSE)=TRUE THEN FALSE
      WHEN processing_status IN ('PENDING_REVIEW','EXCEPTION','UPLOADED','PENDING_EXTRACTION','PROCESSING')
        THEN TRUE
      ELSE FALSE
    END;

CREATE INDEX IF NOT EXISTS idx_ap_invoice_pending_posted
  ON public.AP_INVOICE_SUMMARY(pending, posted);

COMMENT ON COLUMN public.AP_INVOICE_SUMMARY.pending IS
  'PENDING determinant: true while invoice awaits review/approval/posting.';
COMMENT ON COLUMN public.AP_INVOICE_SUMMARY.posted IS
  'POSTED determinant: true only when ledger posting is confirmed. Mirrors is_posted until ledger integration.';
COMMENT ON COLUMN public.AP_INVOICE_SUMMARY.report IS
  'REPORT classification: BS, IS, BOTH, or null until validated.';
COMMENT ON COLUMN public.AP_INVOICE_SUMMARY.cashflow IS
  'CASHFLOW classification: OPERATING, INVESTING, FINANCING, NON_CASH, or null until validated.';
COMMENT ON COLUMN public.AP_INVOICE_SUMMARY.retained_earnings IS
  'Validated retained-earnings impact; null unless supported by accounting close rules.';
