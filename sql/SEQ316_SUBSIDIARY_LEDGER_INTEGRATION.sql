-- SEQ316: Persistent AP subsidiary ledgers + transactional posting integration
-- Additive/idempotent migration for the existing vryx_einvoice_ap database.
-- Run only after a verified PostgreSQL backup. Does NOT approve draft COA/VAT/payment rules.

BEGIN;

DO $$
BEGIN
  IF to_regclass('public.ap_accounting_company') IS NULL
     OR to_regclass('public.ap_active_company') IS NULL
     OR to_regclass('public.ap_invoice_summary') IS NULL
     OR to_regclass('public.ap_journal_headers') IS NULL
     OR to_regclass('public.ap_journal_lines') IS NULL
     OR to_regclass('public.ap_gl_account_master') IS NULL THEN
    RAISE EXCEPTION 'SEQ316 prerequisites missing. Run the approved SEQ315 foundation first.';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM public.ap_accounting_company WHERE company_code=1 AND is_active=TRUE AND is_approved=TRUE) THEN
    RAISE EXCEPTION 'Company Code 1 must exist, be active and approved before SEQ316.';
  END IF;
END $$;

-- Supplier subsidiary ledger is invoice-level operational detail. It does not invent
-- synthetic debit/credit postings when an invoice is settled directly by cash/bank.
CREATE TABLE IF NOT EXISTS public.AP_SUPPLIER_SUBSIDIARY_LEDGER (
  supplier_ledger_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  company_code INTEGER NOT NULL REFERENCES public.AP_ACCOUNTING_COMPANY(company_code),
  journal_id UUID NOT NULL UNIQUE REFERENCES public.AP_JOURNAL_HEADERS(journal_id) ON DELETE RESTRICT,
  invoice_id UUID NOT NULL REFERENCES public.AP_INVOICE_SUMMARY(invoice_id) ON DELETE RESTRICT,
  journal_number VARCHAR(80) NOT NULL,
  supplier_name TEXT NOT NULL,
  invoice_number VARCHAR(160),
  posting_date DATE NOT NULL,
  currency CHAR(3) NOT NULL DEFAULT 'AED',
  invoice_amount_aed NUMERIC(18,2) NOT NULL CHECK (invoice_amount_aed >= 0),
  payment_category VARCHAR(40),
  payment_status VARCHAR(30),
  journal_status VARCHAR(20) NOT NULL CHECK (journal_status='POSTED'),
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Expense subsidiary ledger is line-level and contains only approved EXPENSE GL lines.
CREATE TABLE IF NOT EXISTS public.AP_EXPENSE_SUBSIDIARY_LEDGER (
  expense_ledger_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  company_code INTEGER NOT NULL REFERENCES public.AP_ACCOUNTING_COMPANY(company_code),
  journal_line_id UUID NOT NULL UNIQUE REFERENCES public.AP_JOURNAL_LINES(journal_line_id) ON DELETE RESTRICT,
  journal_id UUID NOT NULL REFERENCES public.AP_JOURNAL_HEADERS(journal_id) ON DELETE RESTRICT,
  invoice_id UUID NOT NULL REFERENCES public.AP_INVOICE_SUMMARY(invoice_id) ON DELETE RESTRICT,
  journal_number VARCHAR(80) NOT NULL,
  supplier_name TEXT,
  invoice_number VARCHAR(160),
  posting_date DATE NOT NULL,
  account_code VARCHAR(40) NOT NULL,
  account_name TEXT NOT NULL,
  expense_description TEXT NOT NULL,
  debit NUMERIC(18,2) NOT NULL DEFAULT 0 CHECK (debit >= 0),
  credit NUMERIC(18,2) NOT NULL DEFAULT 0 CHECK (credit >= 0),
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  CHECK (NOT (debit > 0 AND credit > 0))
);

CREATE INDEX IF NOT EXISTS idx_ap_supplier_subledger_company_supplier_date
  ON public.AP_SUPPLIER_SUBSIDIARY_LEDGER(company_code,supplier_name,posting_date);
CREATE INDEX IF NOT EXISTS idx_ap_expense_subledger_company_account_date
  ON public.AP_EXPENSE_SUBSIDIARY_LEDGER(company_code,account_code,posting_date);
CREATE INDEX IF NOT EXISTS idx_ap_expense_subledger_invoice
  ON public.AP_EXPENSE_SUBSIDIARY_LEDGER(company_code,invoice_id);

CREATE OR REPLACE FUNCTION public.ap_seq316_sync_subsidiary_ledgers()
RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE v_invoice_total NUMERIC(18,2);
BEGIN
  IF NEW.journal_status='POSTED' AND OLD.journal_status IS DISTINCT FROM 'POSTED' THEN
    IF NEW.company_code IS NULL THEN
      RAISE EXCEPTION 'Cannot create subsidiary ledger rows: journal company_code is missing.';
    END IF;
    IF NOT EXISTS (
      SELECT 1 FROM public.AP_INVOICE_SUMMARY i
      WHERE i.invoice_id=NEW.invoice_id AND i.company_code=NEW.company_code
    ) THEN
      RAISE EXCEPTION 'Journal company code does not match its source invoice.';
    END IF;

    v_invoice_total := NEW.total_debit;
    INSERT INTO public.AP_SUPPLIER_SUBSIDIARY_LEDGER
      (company_code,journal_id,invoice_id,journal_number,supplier_name,invoice_number,
       posting_date,currency,invoice_amount_aed,payment_category,payment_status,journal_status)
    VALUES
      (NEW.company_code,NEW.journal_id,NEW.invoice_id,NEW.journal_number,
       COALESCE(NULLIF(NEW.supplier_name,''),'Unknown Supplier'),NEW.source_invoice_number,
       NEW.posting_date,'AED',v_invoice_total,NEW.payment_category,NEW.payment_status,'POSTED')
    ON CONFLICT (journal_id) DO NOTHING;

    INSERT INTO public.AP_EXPENSE_SUBSIDIARY_LEDGER
      (company_code,journal_line_id,journal_id,invoice_id,journal_number,supplier_name,
       invoice_number,posting_date,account_code,account_name,expense_description,debit,credit)
    SELECT NEW.company_code,l.journal_line_id,NEW.journal_id,NEW.invoice_id,NEW.journal_number,
           NEW.supplier_name,NEW.source_invoice_number,NEW.posting_date,l.account_code,
           COALESCE(a.account_name,l.account_name_snapshot),l.line_description,l.debit,l.credit
    FROM public.AP_JOURNAL_LINES l
    JOIN public.AP_GL_ACCOUNT_MASTER a
      ON a.account_code=l.account_code AND a.company_code=NEW.company_code
    WHERE l.journal_id=NEW.journal_id
      AND a.account_type='EXPENSE'
      AND l.debit > 0
    ON CONFLICT (journal_line_id) DO NOTHING;

    IF NOT EXISTS (SELECT 1 FROM public.AP_SUPPLIER_SUBSIDIARY_LEDGER WHERE journal_id=NEW.journal_id) THEN
      RAISE EXCEPTION 'Supplier subsidiary ledger synchronization failed for journal %.',NEW.journal_number;
    END IF;
    IF EXISTS (
      SELECT 1 FROM public.AP_JOURNAL_LINES l
      JOIN public.AP_GL_ACCOUNT_MASTER a ON a.account_code=l.account_code AND a.company_code=NEW.company_code
      WHERE l.journal_id=NEW.journal_id AND a.account_type='EXPENSE' AND l.debit>0
        AND NOT EXISTS (SELECT 1 FROM public.AP_EXPENSE_SUBSIDIARY_LEDGER e WHERE e.journal_line_id=l.journal_line_id)
    ) THEN
      RAISE EXCEPTION 'Expense subsidiary ledger synchronization incomplete for journal %.',NEW.journal_number;
    END IF;
  END IF;
  RETURN NEW;
END $$;

DROP TRIGGER IF EXISTS trg_ap_seq315_sync_subledgers ON public.AP_JOURNAL_HEADERS;
DROP TRIGGER IF EXISTS trg_ap_seq316_sync_subsidiary_ledgers ON public.AP_JOURNAL_HEADERS;
CREATE TRIGGER trg_ap_seq316_sync_subsidiary_ledgers
AFTER UPDATE OF journal_status ON public.AP_JOURNAL_HEADERS
FOR EACH ROW EXECUTE FUNCTION public.ap_seq316_sync_subsidiary_ledgers();

-- Backfill already-posted journals safely. Unique constraints make reruns idempotent.
INSERT INTO public.AP_SUPPLIER_SUBSIDIARY_LEDGER
  (company_code,journal_id,invoice_id,journal_number,supplier_name,invoice_number,
   posting_date,currency,invoice_amount_aed,payment_category,payment_status,journal_status)
SELECT h.company_code,h.journal_id,h.invoice_id,h.journal_number,
       COALESCE(NULLIF(h.supplier_name,''),'Unknown Supplier'),h.source_invoice_number,
       h.posting_date,'AED',h.total_debit,h.payment_category,h.payment_status,'POSTED'
FROM public.AP_JOURNAL_HEADERS h
WHERE h.journal_status='POSTED' AND h.company_code IS NOT NULL
ON CONFLICT (journal_id) DO NOTHING;

INSERT INTO public.AP_EXPENSE_SUBSIDIARY_LEDGER
  (company_code,journal_line_id,journal_id,invoice_id,journal_number,supplier_name,
   invoice_number,posting_date,account_code,account_name,expense_description,debit,credit)
SELECT h.company_code,l.journal_line_id,h.journal_id,h.invoice_id,h.journal_number,
       h.supplier_name,h.source_invoice_number,h.posting_date,l.account_code,
       COALESCE(a.account_name,l.account_name_snapshot),l.line_description,l.debit,l.credit
FROM public.AP_JOURNAL_HEADERS h
JOIN public.AP_JOURNAL_LINES l ON l.journal_id=h.journal_id
JOIN public.AP_GL_ACCOUNT_MASTER a ON a.account_code=l.account_code AND a.company_code=h.company_code
WHERE h.journal_status='POSTED' AND a.account_type='EXPENSE' AND l.debit>0
ON CONFLICT (journal_line_id) DO NOTHING;

CREATE OR REPLACE VIEW public.V_AP_SUPPLIER_SUBSIDIARY_LEDGER_BY_COMPANY AS
SELECT company_code,supplier_name,invoice_number,journal_number,posting_date,currency,
       invoice_amount_aed,payment_category,payment_status,journal_status
FROM public.AP_SUPPLIER_SUBSIDIARY_LEDGER;

CREATE OR REPLACE VIEW public.V_AP_EXPENSE_SUBSIDIARY_LEDGER_BY_COMPANY AS
SELECT company_code,posting_date,journal_number,invoice_number,supplier_name,
       account_code,account_name,expense_description,debit,credit
FROM public.AP_EXPENSE_SUBSIDIARY_LEDGER;

COMMIT;

-- Post-install verification (read-only):
-- SELECT COUNT(*) FROM public.AP_SUPPLIER_SUBSIDIARY_LEDGER;
-- SELECT COUNT(*) FROM public.AP_EXPENSE_SUBSIDIARY_LEDGER;
-- SELECT tgname FROM pg_trigger WHERE tgrelid='public.ap_journal_headers'::regclass AND NOT tgisinternal;
