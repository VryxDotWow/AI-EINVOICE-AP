-- Sequence 222: additive AP journal foundation.
-- No account codes, bank accounts, VAT rates, or recovery assumptions are invented.
-- Apply only after a verified PostgreSQL backup and schema review.

BEGIN;

CREATE TABLE IF NOT EXISTS public.AP_GL_ACCOUNT_MASTER (
    account_code VARCHAR(40) PRIMARY KEY,
    account_name TEXT NOT NULL,
    account_type VARCHAR(24) NOT NULL CHECK
      (account_type IN ('ASSET','LIABILITY','EQUITY','INCOME','EXPENSE','CONTRA_ASSET')),
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS public.AP_ACCOUNTING_RULE_CONFIG (
    config_key VARCHAR(80) PRIMARY KEY,
    config_value JSONB NOT NULL DEFAULT '{}'::jsonb,
    approval_status VARCHAR(24) NOT NULL DEFAULT 'STANDBY'
      CHECK (approval_status IN ('STANDBY','PENDING_APPROVAL','APPROVED')),
    approved_by VARCHAR(160),
    approved_at TIMESTAMPTZ,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

INSERT INTO public.AP_ACCOUNTING_RULE_CONFIG(config_key, config_value, approval_status)
VALUES
 ('COMPANY_COA', '{}'::jsonb, 'STANDBY'),
 ('VAT_RECOVERY_POLICY', '{}'::jsonb, 'STANDBY'),
 ('POSTING_POLICY', '{"require_approved_line_gl":true,"require_payment_evidence":true,"require_balanced_journal":true}'::jsonb, 'STANDBY')
ON CONFLICT (config_key) DO NOTHING;

CREATE TABLE IF NOT EXISTS public.AP_PAYMENT_ACCOUNT_MAP (
    payment_category VARCHAR(40) PRIMARY KEY,
    account_code VARCHAR(40) NOT NULL REFERENCES public.AP_GL_ACCOUNT_MASTER(account_code)
      ON UPDATE RESTRICT ON DELETE RESTRICT,
    requires_evidence BOOLEAN NOT NULL DEFAULT TRUE,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    approved_by VARCHAR(160),
    approved_at TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS public.AP_VAT_TREATMENT_MAP (
    vat_code VARCHAR(40) PRIMARY KEY,
    description TEXT NOT NULL,
    recoverability VARCHAR(20) NOT NULL CHECK
      (recoverability IN ('RECOVERABLE','NON_RECOVERABLE','PARTIAL','REVIEW')),
    recovery_percentage NUMERIC(7,4),
    input_vat_account_code VARCHAR(40) REFERENCES public.AP_GL_ACCOUNT_MASTER(account_code)
      ON UPDATE RESTRICT ON DELETE RESTRICT,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    approved_by VARCHAR(160),
    approved_at TIMESTAMPTZ,
    CHECK (recovery_percentage IS NULL OR recovery_percentage BETWEEN 0 AND 100),
    CHECK (
      (recoverability='RECOVERABLE' AND recovery_percentage IN (100,100.0000))
      OR recoverability<>'RECOVERABLE'
    )
);

CREATE TABLE IF NOT EXISTS public.AP_JOURNAL_HEADERS (
    journal_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    journal_number VARCHAR(80) NOT NULL UNIQUE,
    invoice_id UUID NOT NULL UNIQUE REFERENCES public.AP_INVOICE_SUMMARY(invoice_id)
      ON UPDATE RESTRICT ON DELETE RESTRICT,
    journal_type VARCHAR(32) NOT NULL DEFAULT 'AP_INVOICE',
    journal_status VARCHAR(20) NOT NULL DEFAULT 'DRAFT'
      CHECK (journal_status IN ('DRAFT','POSTED','REVERSED')),
    posting_date DATE NOT NULL,
    currency CHAR(3) NOT NULL,
    payment_method_text VARCHAR(80),
    payment_category VARCHAR(40),
    payment_status VARCHAR(30),
    source_invoice_number VARCHAR(160),
    supplier_name TEXT,
    narration TEXT NOT NULL,
    total_debit NUMERIC(18,2) NOT NULL DEFAULT 0,
    total_credit NUMERIC(18,2) NOT NULL DEFAULT 0,
    source_snapshot JSONB NOT NULL DEFAULT '{}'::jsonb,
    posted_by VARCHAR(160),
    posted_at TIMESTAMPTZ,
    reversal_of_journal_id UUID REFERENCES public.AP_JOURNAL_HEADERS(journal_id)
      ON UPDATE RESTRICT ON DELETE RESTRICT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CHECK (total_debit >= 0 AND total_credit >= 0),
    CHECK (journal_status <> 'POSTED' OR
           (posted_by IS NOT NULL AND posted_at IS NOT NULL AND total_debit=total_credit))
);

CREATE TABLE IF NOT EXISTS public.AP_JOURNAL_LINES (
    journal_line_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    journal_id UUID NOT NULL REFERENCES public.AP_JOURNAL_HEADERS(journal_id)
      ON UPDATE RESTRICT ON DELETE RESTRICT,
    line_number INTEGER NOT NULL,
    account_code VARCHAR(40) NOT NULL REFERENCES public.AP_GL_ACCOUNT_MASTER(account_code)
      ON UPDATE RESTRICT ON DELETE RESTRICT,
    account_name_snapshot TEXT NOT NULL,
    line_description TEXT NOT NULL,
    debit NUMERIC(18,2) NOT NULL DEFAULT 0,
    credit NUMERIC(18,2) NOT NULL DEFAULT 0,
    vat_code VARCHAR(40),
    vat_amount NUMERIC(18,2) NOT NULL DEFAULT 0,
    source_invoice_item_id UUID REFERENCES public.AP_INVOICE_ITEMS(invoice_item_id)
      ON UPDATE RESTRICT ON DELETE RESTRICT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(journal_id,line_number),
    CHECK (debit >= 0 AND credit >= 0),
    CHECK (NOT (debit > 0 AND credit > 0)),
    CHECK (debit > 0 OR credit > 0)
);

CREATE TABLE IF NOT EXISTS public.AP_JOURNAL_AUDIT (
    journal_audit_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    journal_id UUID NOT NULL REFERENCES public.AP_JOURNAL_HEADERS(journal_id)
      ON UPDATE RESTRICT ON DELETE RESTRICT,
    event_type VARCHAR(60) NOT NULL,
    actor VARCHAR(160),
    event_details JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_ap_journal_invoice_status
 ON public.AP_JOURNAL_HEADERS(invoice_id,journal_status);
CREATE INDEX IF NOT EXISTS idx_ap_journal_lines_account
 ON public.AP_JOURNAL_LINES(account_code,journal_id);
CREATE INDEX IF NOT EXISTS idx_ap_journal_posting_date
 ON public.AP_JOURNAL_HEADERS(posting_date,journal_status);

-- Prevent deletion or financial mutation of invoices once journal posting is confirmed.
CREATE OR REPLACE FUNCTION public.ap_guard_posted_invoice_immutable()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP='DELETE' THEN
    IF COALESCE(OLD.is_posted,FALSE) OR EXISTS (
      SELECT 1 FROM public.AP_JOURNAL_HEADERS
      WHERE invoice_id=OLD.invoice_id AND journal_status='POSTED'
    ) THEN
      RAISE EXCEPTION 'Posted AP invoices are immutable; use a linked reversal or adjustment journal.';
    END IF;
    RETURN OLD;
  END IF;

  IF COALESCE(OLD.is_posted,FALSE) OR EXISTS (
    SELECT 1 FROM public.AP_JOURNAL_HEADERS
    WHERE invoice_id=OLD.invoice_id AND journal_status='POSTED'
  ) THEN
    IF NEW.deleted_flag IS DISTINCT FROM OLD.deleted_flag
       OR NEW.supplier_name IS DISTINCT FROM OLD.supplier_name
       OR NEW.supplier_trn IS DISTINCT FROM OLD.supplier_trn
       OR NEW.invoice_number IS DISTINCT FROM OLD.invoice_number
       OR NEW.invoice_date IS DISTINCT FROM OLD.invoice_date
       OR NEW.transaction_date IS DISTINCT FROM OLD.transaction_date
       OR NEW.subtotal IS DISTINCT FROM OLD.subtotal
       OR NEW.vat_amount IS DISTINCT FROM OLD.vat_amount
       OR NEW.total_amount IS DISTINCT FROM OLD.total_amount
       OR NEW.payment_method_text IS DISTINCT FROM OLD.payment_method_text
       OR NEW.payment_category IS DISTINCT FROM OLD.payment_category
       OR NEW.payment_status IS DISTINCT FROM OLD.payment_status
       OR NEW.is_posted IS DISTINCT FROM OLD.is_posted THEN
      RAISE EXCEPTION 'Posted AP invoices are immutable; use a linked reversal or adjustment journal.';
    END IF;
  END IF;

  IF COALESCE(NEW.is_posted,FALSE)=TRUE AND COALESCE(OLD.is_posted,FALSE)=FALSE
     AND NOT EXISTS (
       SELECT 1 FROM public.AP_JOURNAL_HEADERS
       WHERE invoice_id=NEW.invoice_id AND journal_status='POSTED'
     ) THEN
    RAISE EXCEPTION 'Invoice cannot be marked posted without a finalized balanced AP journal.';
  END IF;
  RETURN NEW;
END $$;

DROP TRIGGER IF EXISTS trg_ap_guard_posted_invoice_immutable ON public.AP_INVOICE_SUMMARY;
CREATE TRIGGER trg_ap_guard_posted_invoice_immutable
BEFORE UPDATE OR DELETE ON public.AP_INVOICE_SUMMARY
FOR EACH ROW EXECUTE FUNCTION public.ap_guard_posted_invoice_immutable();

-- Finalized journal headers and their lines are append-only.
CREATE OR REPLACE FUNCTION public.ap_guard_posted_journal_header()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF OLD.journal_status='POSTED' THEN
    RAISE EXCEPTION 'Posted journals cannot be updated or deleted; create a linked reversal/adjustment.';
  END IF;
  IF TG_OP='DELETE' THEN RETURN OLD; END IF;
  RETURN NEW;
END $$;

DROP TRIGGER IF EXISTS trg_ap_guard_posted_journal_header ON public.AP_JOURNAL_HEADERS;
CREATE TRIGGER trg_ap_guard_posted_journal_header
BEFORE UPDATE OR DELETE ON public.AP_JOURNAL_HEADERS
FOR EACH ROW EXECUTE FUNCTION public.ap_guard_posted_journal_header();

CREATE OR REPLACE FUNCTION public.ap_guard_posted_journal_line()
RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE v_status VARCHAR(20);
BEGIN
  SELECT journal_status INTO v_status
  FROM public.AP_JOURNAL_HEADERS
  WHERE journal_id=COALESCE(OLD.journal_id,NEW.journal_id);
  IF v_status='POSTED' THEN
    RAISE EXCEPTION 'Lines belonging to a posted journal are immutable.';
  END IF;
  IF TG_OP='DELETE' THEN RETURN OLD; END IF;
  RETURN NEW;
END $$;

DROP TRIGGER IF EXISTS trg_ap_guard_posted_journal_line ON public.AP_JOURNAL_LINES;
CREATE TRIGGER trg_ap_guard_posted_journal_line
BEFORE UPDATE OR DELETE ON public.AP_JOURNAL_LINES
FOR EACH ROW EXECUTE FUNCTION public.ap_guard_posted_journal_line();

-- A journal can only be finalized when it contains balanced, valid lines.
CREATE OR REPLACE FUNCTION public.ap_validate_journal_posting()
RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE v_debit NUMERIC(18,2); v_credit NUMERIC(18,2); v_count INTEGER;
BEGIN
  IF NEW.journal_status='POSTED' AND OLD.journal_status<>'POSTED' THEN
    SELECT COUNT(*),COALESCE(SUM(debit),0),COALESCE(SUM(credit),0)
      INTO v_count,v_debit,v_credit
      FROM public.AP_JOURNAL_LINES WHERE journal_id=NEW.journal_id;
    IF v_count<2 OR v_debit<=0 OR v_debit<>v_credit THEN
      RAISE EXCEPTION 'Journal must contain at least two lines and balance exactly before posting.';
    END IF;
    NEW.total_debit := v_debit;
    NEW.total_credit := v_credit;
    IF NEW.posted_at IS NULL THEN NEW.posted_at:=NOW(); END IF;
    IF NEW.posted_by IS NULL OR btrim(NEW.posted_by)='' THEN
      RAISE EXCEPTION 'posted_by is required to finalize a journal.';
    END IF;
  END IF;
  RETURN NEW;
END $$;

DROP TRIGGER IF EXISTS trg_ap_validate_journal_posting ON public.AP_JOURNAL_HEADERS;
CREATE TRIGGER trg_ap_validate_journal_posting
BEFORE UPDATE OF journal_status ON public.AP_JOURNAL_HEADERS
FOR EACH ROW EXECUTE FUNCTION public.ap_validate_journal_posting();

INSERT INTO public.AP_SYSTEM_AUDIT_LOG(event_type,event_status,actor,event_details)
VALUES ('ACCOUNTING_JOURNAL_FOUNDATION_MIGRATION','PREPARED',CURRENT_USER,
        '{"sequence":222,"note":"Additive journal foundation; no COA or VAT mappings seeded; migration execution must be separately approved."}'::jsonb);

COMMIT;
