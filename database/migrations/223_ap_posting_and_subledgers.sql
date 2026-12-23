-- Sequence 223: AP posting workflow, GL/TB/FS views and subsidiary ledger export support.
-- Requires Sequence 222 journal foundation. Additive; no reset, data deletion or live execution.
BEGIN;

CREATE SEQUENCE IF NOT EXISTS public.ap_journal_number_seq START 1;

ALTER TABLE public.AP_GL_ACCOUNT_MASTER
  ADD COLUMN IF NOT EXISTS main_code VARCHAR(10),
  ADD COLUMN IF NOT EXISTS subcode VARCHAR(10),
  ADD COLUMN IF NOT EXISTS normal_balance VARCHAR(6),
  ADD COLUMN IF NOT EXISTS financial_statement VARCHAR(20),
  ADD COLUMN IF NOT EXISTS statement_section VARCHAR(100),
  ADD COLUMN IF NOT EXISTS is_control_account BOOLEAN NOT NULL DEFAULT FALSE,
  ADD COLUMN IF NOT EXISTS approval_status VARCHAR(20) NOT NULL DEFAULT 'DRAFT',
  ADD COLUMN IF NOT EXISTS accounting_notes TEXT,
  ADD COLUMN IF NOT EXISTS approved_by VARCHAR(160),
  ADD COLUMN IF NOT EXISTS approved_at TIMESTAMPTZ;

DO $$ BEGIN
 IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname='ck_ap_gl_normal_balance' AND conrelid='public.ap_gl_account_master'::regclass) THEN
  ALTER TABLE public.AP_GL_ACCOUNT_MASTER ADD CONSTRAINT ck_ap_gl_normal_balance CHECK (normal_balance IS NULL OR normal_balance IN ('DEBIT','CREDIT'));
 END IF;
 IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname='ck_ap_gl_fs' AND conrelid='public.ap_gl_account_master'::regclass) THEN
  ALTER TABLE public.AP_GL_ACCOUNT_MASTER ADD CONSTRAINT ck_ap_gl_fs CHECK (financial_statement IS NULL OR financial_statement IN ('BALANCE_SHEET','INCOME_STATEMENT'));
 END IF;
 IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname='ck_ap_gl_approval_status' AND conrelid='public.ap_gl_account_master'::regclass) THEN
  ALTER TABLE public.AP_GL_ACCOUNT_MASTER ADD CONSTRAINT ck_ap_gl_approval_status CHECK (approval_status IN ('DRAFT','PENDING_APPROVAL','APPROVED','REJECTED'));
 END IF;
END $$;

CREATE UNIQUE INDEX IF NOT EXISTS uq_ap_gl_main_subcode
  ON public.AP_GL_ACCOUNT_MASTER(main_code,subcode)
  WHERE main_code IS NOT NULL AND subcode IS NOT NULL;

ALTER TABLE public.AP_VAT_TREATMENT_MAP
  ADD COLUMN IF NOT EXISTS vat_rate NUMERIC(8,4),
  ADD COLUMN IF NOT EXISTS approval_status VARCHAR(20) NOT NULL DEFAULT 'DRAFT',
  ADD COLUMN IF NOT EXISTS accounting_notes TEXT,
  ADD COLUMN IF NOT EXISTS approved_by VARCHAR(160),
  ADD COLUMN IF NOT EXISTS approved_at TIMESTAMPTZ;

DO $$ BEGIN
 IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname='ck_ap_vat_approval_status' AND conrelid='public.ap_vat_treatment_map'::regclass) THEN
  ALTER TABLE public.AP_VAT_TREATMENT_MAP ADD CONSTRAINT ck_ap_vat_approval_status CHECK (approval_status IN ('DRAFT','PENDING_APPROVAL','APPROVED','REJECTED'));
 END IF;
END $$;
CREATE UNIQUE INDEX IF NOT EXISTS uq_ap_vat_approved_rate
  ON public.AP_VAT_TREATMENT_MAP(vat_rate)
  WHERE is_active=TRUE AND approval_status='APPROVED' AND vat_rate IS NOT NULL;

ALTER TABLE public.AP_INPUT_VAT
  ADD COLUMN IF NOT EXISTS posting_status VARCHAR(20) NOT NULL DEFAULT 'PENDING',
  ADD COLUMN IF NOT EXISTS journal_id UUID REFERENCES public.AP_JOURNAL_HEADERS(journal_id),
  ADD COLUMN IF NOT EXISTS posting_reference VARCHAR(80),
  ADD COLUMN IF NOT EXISTS posted_at TIMESTAMPTZ;

ALTER TABLE public.AP_INVOICE_SUMMARY
  ADD COLUMN IF NOT EXISTS posted BOOLEAN NOT NULL DEFAULT FALSE,
  ADD COLUMN IF NOT EXISTS pending BOOLEAN NOT NULL DEFAULT TRUE,
  ADD COLUMN IF NOT EXISTS posting_reference VARCHAR(120),
  ADD COLUMN IF NOT EXISTS posted_at TIMESTAMPTZ,
  ADD COLUMN IF NOT EXISTS posted_by VARCHAR(160);

UPDATE public.AP_INVOICE_SUMMARY
SET posted=COALESCE(is_posted,FALSE),
    pending=CASE WHEN COALESCE(is_posted,FALSE) THEN FALSE ELSE TRUE END
WHERE posted IS DISTINCT FROM COALESCE(is_posted,FALSE);

ALTER TABLE public.AP_INVOICE_SUMMARY
  ADD COLUMN IF NOT EXISTS payment_provider VARCHAR(160),
  ADD COLUMN IF NOT EXISTS card_network VARCHAR(30),
  ADD COLUMN IF NOT EXISTS card_type VARCHAR(20),
  ADD COLUMN IF NOT EXISTS masked_card_number VARCHAR(40);
ALTER TABLE public.AP_JOURNAL_HEADERS
  ADD COLUMN IF NOT EXISTS payment_provider VARCHAR(160),
  ADD COLUMN IF NOT EXISTS card_network VARCHAR(30),
  ADD COLUMN IF NOT EXISTS masked_card_number VARCHAR(40),
  ADD COLUMN IF NOT EXISTS source_currency CHAR(3) NOT NULL DEFAULT 'AED',
  ADD COLUMN IF NOT EXISTS exchange_rate NUMERIC(18,8) NOT NULL DEFAULT 1,
  ADD COLUMN IF NOT EXISTS exchange_rate_date DATE,
  ADD COLUMN IF NOT EXISTS source_total_amount NUMERIC(18,2);

CREATE TABLE IF NOT EXISTS public.AP_CARD_PAYMENT_ACCOUNT_MAP (
  card_payment_map_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  bank_name VARCHAR(160) NOT NULL,
  card_network VARCHAR(30) NOT NULL CHECK (card_network IN ('VISA','MASTERCARD','AMEX','OTHER')),
  masked_card_number VARCHAR(40),
  account_code VARCHAR(40) NOT NULL REFERENCES public.AP_GL_ACCOUNT_MASTER(account_code)
    ON UPDATE RESTRICT ON DELETE RESTRICT,
  is_active BOOLEAN NOT NULL DEFAULT FALSE,
  approval_status VARCHAR(20) NOT NULL DEFAULT 'DRAFT'
    CHECK (approval_status IN ('DRAFT','PENDING_APPROVAL','APPROVED','REJECTED')),
  approved_by VARCHAR(160),
  approved_at TIMESTAMPTZ,
  notes TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_ap_card_payment_mapping
  ON public.AP_CARD_PAYMENT_ACCOUNT_MAP(LOWER(bank_name),UPPER(card_network),COALESCE(masked_card_number,''))
  WHERE is_active=TRUE AND approval_status='APPROVED';

CREATE TABLE IF NOT EXISTS public.AP_DEBIT_CARD_ACCOUNT_MAP (
  debit_card_map_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  bank_name VARCHAR(160) NOT NULL,
  card_network VARCHAR(30) NOT NULL CHECK (card_network IN ('VISA','MASTERCARD','AMEX','OTHER')),
  masked_card_number VARCHAR(40),
  account_code VARCHAR(40) NOT NULL REFERENCES public.AP_GL_ACCOUNT_MASTER(account_code)
    ON UPDATE RESTRICT ON DELETE RESTRICT,
  is_active BOOLEAN NOT NULL DEFAULT FALSE,
  approval_status VARCHAR(20) NOT NULL DEFAULT 'DRAFT'
    CHECK (approval_status IN ('DRAFT','PENDING_APPROVAL','APPROVED','REJECTED')),
  approved_by VARCHAR(160),
  approved_at TIMESTAMPTZ,
  notes TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_ap_debit_card_mapping
  ON public.AP_DEBIT_CARD_ACCOUNT_MAP(LOWER(bank_name),UPPER(card_network),COALESCE(masked_card_number,''))
  WHERE is_active=TRUE AND approval_status='APPROVED';

CREATE TABLE IF NOT EXISTS public.AP_PREPAID_CARD_ACCOUNT_MAP (
  prepaid_card_map_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  issuer_name VARCHAR(160) NOT NULL,
  card_network VARCHAR(30) NOT NULL CHECK (card_network IN ('VISA','MASTERCARD','AMEX','OTHER','NOL','NOT_APPLICABLE')),
  masked_card_number VARCHAR(40),
  account_code VARCHAR(40) NOT NULL REFERENCES public.AP_GL_ACCOUNT_MASTER(account_code)
    ON UPDATE RESTRICT ON DELETE RESTRICT,
  is_active BOOLEAN NOT NULL DEFAULT FALSE,
  approval_status VARCHAR(20) NOT NULL DEFAULT 'DRAFT'
    CHECK (approval_status IN ('DRAFT','PENDING_APPROVAL','APPROVED','REJECTED')),
  approved_by VARCHAR(160),
  approved_at TIMESTAMPTZ,
  notes TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_ap_prepaid_card_mapping
  ON public.AP_PREPAID_CARD_ACCOUNT_MAP(LOWER(issuer_name),UPPER(card_network),COALESCE(masked_card_number,''))
  WHERE is_active=TRUE AND approval_status='APPROVED';

DO $$ BEGIN
 IF EXISTS (SELECT 1 FROM pg_constraint WHERE conname='ck_ap_invoice_payment_category' AND conrelid='public.ap_invoice_summary'::regclass) THEN
  ALTER TABLE public.AP_INVOICE_SUMMARY DROP CONSTRAINT ck_ap_invoice_payment_category;
 END IF;
 ALTER TABLE public.AP_INVOICE_SUMMARY
  ADD CONSTRAINT ck_ap_invoice_payment_category
  CHECK (payment_category IN ('Cash','Credit Card','Cash in Bank','Prepaid Card','UNKNOWN'));
END $$;

CREATE TABLE IF NOT EXISTS public.AP_SUBLEDGER_EXPORT_LOG (
  export_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  journal_line_id UUID NOT NULL REFERENCES public.AP_JOURNAL_LINES(journal_line_id) ON DELETE RESTRICT,
  export_type VARCHAR(24) NOT NULL CHECK (export_type IN ('SUPPLIER','EXPENSE')),
  folder_path TEXT NOT NULL,
  workbook_path TEXT NOT NULL,
  exported_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  UNIQUE(journal_line_id,export_type)
);

CREATE OR REPLACE VIEW public.V_AP_GENERAL_LEDGER AS
SELECT h.posting_date,h.journal_number,h.journal_id,h.invoice_id,
       h.source_invoice_number AS invoice_number,h.supplier_name,
       h.source_currency,h.exchange_rate,h.exchange_rate_date,h.source_total_amount,
       l.journal_line_id,l.line_number,l.account_code,
       l.account_name_snapshot AS gl_description,l.line_description,
       l.debit,l.credit,l.vat_code,l.vat_amount,
       l.source_invoice_item_id
FROM public.AP_JOURNAL_HEADERS h
JOIN public.AP_JOURNAL_LINES l ON l.journal_id=h.journal_id
WHERE h.journal_status='POSTED';

CREATE OR REPLACE VIEW public.V_AP_TRIAL_BALANCE AS
SELECT a.account_code,a.account_name,a.account_type,a.normal_balance,
       a.financial_statement,a.statement_section,
       COALESCE(SUM(g.debit),0)::NUMERIC(18,2) AS total_debit,
       COALESCE(SUM(g.credit),0)::NUMERIC(18,2) AS total_credit,
       CASE WHEN a.normal_balance='CREDIT'
            THEN COALESCE(SUM(g.credit-g.debit),0)
            ELSE COALESCE(SUM(g.debit-g.credit),0)
       END::NUMERIC(18,2) AS balance
FROM public.AP_GL_ACCOUNT_MASTER a
LEFT JOIN public.V_AP_GENERAL_LEDGER g ON g.account_code=a.account_code
WHERE a.is_active=TRUE AND a.approval_status='APPROVED'
GROUP BY a.account_code,a.account_name,a.account_type,a.normal_balance,
         a.financial_statement,a.statement_section;

CREATE OR REPLACE VIEW public.V_AP_FINANCIAL_STATEMENT_SUMMARY AS
SELECT financial_statement,statement_section,account_type,
       SUM(CASE WHEN normal_balance='CREDIT' THEN total_credit-total_debit
                ELSE total_debit-total_credit END)::NUMERIC(18,2) AS balance
FROM public.V_AP_TRIAL_BALANCE
WHERE financial_statement IS NOT NULL
GROUP BY financial_statement,statement_section,account_type;

CREATE OR REPLACE VIEW public.V_AP_INPUT_VAT_POSTED AS
SELECT h.posting_date,h.journal_number,h.invoice_id,h.source_invoice_number AS invoice_number,
       h.supplier_name,l.account_code,l.account_name_snapshot AS gl_description,
       l.vat_code,l.vat_amount,l.debit AS input_vat_debit
FROM public.AP_JOURNAL_HEADERS h
JOIN public.AP_JOURNAL_LINES l ON l.journal_id=h.journal_id
JOIN public.AP_GL_ACCOUNT_MASTER a ON a.account_code=l.account_code
WHERE h.journal_status='POSTED'
  AND l.vat_code IS NOT NULL
  AND l.debit>0
  AND a.account_type='ASSET';

COMMENT ON VIEW public.V_AP_GENERAL_LEDGER IS 'Posted AP journal lines only; source of GL balances.';
COMMENT ON VIEW public.V_AP_TRIAL_BALANCE IS 'AP-scope trial balance derived exclusively from posted AP journal lines.';
COMMENT ON VIEW public.V_AP_FINANCIAL_STATEMENT_SUMMARY IS 'AP-scope statement summary; full company statements require non-AP GL, AR, opening balances and period-close data.';
COMMENT ON VIEW public.V_AP_INPUT_VAT_POSTED IS 'Posted recoverable input VAT journal debits only; extraction-stage VAT is not included.';

COMMIT;
