-- Sequence 154: approval/reversal controls and durable audit history.
-- Additive only. Does not modify OCR, TXT extraction, invoice values or existing records.

ALTER TABLE public.AP_INVOICE_SUMMARY
  ADD COLUMN IF NOT EXISTS approval_status VARCHAR(24) NOT NULL DEFAULT 'PENDING',
  ADD COLUMN IF NOT EXISTS approved_at TIMESTAMPTZ,
  ADD COLUMN IF NOT EXISTS approved_by_label VARCHAR(160),
  ADD COLUMN IF NOT EXISTS reversed_at TIMESTAMPTZ,
  ADD COLUMN IF NOT EXISTS reversal_reason TEXT,
  ADD COLUMN IF NOT EXISTS posting_reference VARCHAR(120),
  ADD COLUMN IF NOT EXISTS posted_at TIMESTAMPTZ,
  ADD COLUMN IF NOT EXISTS posted_by VARCHAR(160);

UPDATE public.AP_INVOICE_SUMMARY
SET approval_status = CASE
      WHEN COALESCE(is_posted,FALSE) THEN 'APPROVED'
      WHEN processing_status='PROCESSED' THEN 'APPROVED'
      ELSE 'PENDING'
    END,
    approved_at = COALESCE(approved_at, uploaded_at)
WHERE approval_status='PENDING' AND processing_status='PROCESSED';

DO $$
DECLARE r RECORD;
BEGIN
  FOR r IN
    SELECT conname FROM pg_constraint
    WHERE conrelid='public.ap_invoice_audit_log'::regclass AND contype='f'
  LOOP
    EXECUTE format('ALTER TABLE public.ap_invoice_audit_log DROP CONSTRAINT %I', r.conname);
  END LOOP;
END $$;
ALTER TABLE public.AP_INVOICE_AUDIT_LOG ALTER COLUMN invoice_id DROP NOT NULL;
ALTER TABLE public.AP_INVOICE_AUDIT_LOG
  ADD CONSTRAINT fk_ap_invoice_audit_invoice_keep_history
  FOREIGN KEY (invoice_id) REFERENCES public.AP_INVOICE_SUMMARY(invoice_id) ON DELETE SET NULL;

DO $$
DECLARE r RECORD;
BEGIN
  FOR r IN
    SELECT conname FROM pg_constraint
    WHERE conrelid='public.ap_upload_intake_audit_log'::regclass AND contype='f'
  LOOP
    EXECUTE format('ALTER TABLE public.ap_upload_intake_audit_log DROP CONSTRAINT %I', r.conname);
  END LOOP;
END $$;
ALTER TABLE public.AP_UPLOAD_INTAKE_AUDIT_LOG ALTER COLUMN intake_id DROP NOT NULL;
ALTER TABLE public.AP_UPLOAD_INTAKE_AUDIT_LOG
  ADD CONSTRAINT fk_ap_upload_audit_intake_keep_history
  FOREIGN KEY (intake_id) REFERENCES public.AP_UPLOAD_INTAKE_QUEUE(intake_id) ON DELETE SET NULL;

ALTER TABLE public.AP_CLASSIFICATION_AUDIT
  ADD COLUMN IF NOT EXISTS intake_snapshot JSONB NOT NULL DEFAULT '{}'::jsonb;
DO $$
DECLARE r RECORD;
BEGIN
  FOR r IN
    SELECT conname FROM pg_constraint
    WHERE conrelid='public.ap_classification_audit'::regclass AND contype='f'
      AND confrelid='public.ap_upload_intake_queue'::regclass
  LOOP
    EXECUTE format('ALTER TABLE public.ap_classification_audit DROP CONSTRAINT %I', r.conname);
  END LOOP;
END $$;
ALTER TABLE public.AP_CLASSIFICATION_AUDIT ALTER COLUMN intake_id DROP NOT NULL;
ALTER TABLE public.AP_CLASSIFICATION_AUDIT
  ADD CONSTRAINT fk_ap_classification_audit_intake_keep_history
  FOREIGN KEY (intake_id) REFERENCES public.AP_UPLOAD_INTAKE_QUEUE(intake_id) ON DELETE SET NULL;

CREATE TABLE IF NOT EXISTS public.AP_SYSTEM_AUDIT_LOG (
  system_audit_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  event_type VARCHAR(100) NOT NULL,
  event_status VARCHAR(30) NOT NULL DEFAULT 'SUCCESS',
  actor VARCHAR(160),
  event_details JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_ap_system_audit_time
  ON public.AP_SYSTEM_AUDIT_LOG(created_at DESC);

CREATE TABLE IF NOT EXISTS public.AP_REVERSAL_CASES (
  reversal_case_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  invoice_id UUID REFERENCES public.AP_INVOICE_SUMMARY(invoice_id) ON DELETE SET NULL,
  invoice_snapshot JSONB NOT NULL DEFAULT '{}'::jsonb,
  reason TEXT NOT NULL,
  case_status VARCHAR(30) NOT NULL DEFAULT 'OPEN'
    CHECK (case_status IN ('OPEN','ANALYZED','AWAITING_AUTHORIZATION','REVERSED','CANCELLED','BLOCKED')),
  analysis JSONB NOT NULL DEFAULT '{}'::jsonb,
  analysis_source VARCHAR(80) NOT NULL DEFAULT 'RULE_BASED',
  created_by VARCHAR(160),
  authorized_by VARCHAR(160),
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_ap_reversal_cases_invoice
  ON public.AP_REVERSAL_CASES(invoice_id, created_at DESC);

COMMENT ON COLUMN public.AP_INVOICE_SUMMARY.approval_status IS
  'Sequence 154 approval state. PENDING, APPROVED, or REVERSED; does not imply GL posting.';
COMMENT ON COLUMN public.AP_INVOICE_SUMMARY.posting_reference IS
  'External/ledger posting reference, populated only after a real posting integration confirms success.';
