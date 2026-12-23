-- VRYX AI E-INVOICING AP — MODULAR JOURNAL RULE LIBRARY / POSTGRESQL MIGRATION
-- Version: 1.0
-- Target database: vryx_einvoice_ap (connect to this existing database before execution)
-- Scope: additive SQL objects only. No application code, OCR, UI, workbook automation,
-- existing invoice data deletion, database creation, or existing table recreation.
--
-- IMPORTANT PRE-EXECUTION:
-- 1) Take and verify a current PostgreSQL backup.
-- 2) Confirm current_database() = 'vryx_einvoice_ap'.
-- 3) Review the actual public.AP_INVOICE_SUMMARY schema and confirm its invoice primary key is invoice_id.
-- 4) This migration expects public.AP_INVOICE_SUMMARY and a status-like column named one of:
--    posting_status, status, invoice_status, processing_status.
--    It checks the source invoice status at journal creation/finalization.
-- 5) Run as a database owner/migration administrator. The normal application role should not own
--    these objects or be able to disable triggers.
-- 6) This script is designed to be additive and rerunnable. It does not insert any journals.
--
-- POSTED invoice and journal protection:
-- - Application-level and normal-role DELETE/UPDATE are blocked for POSTED invoices.
-- - Posted/reversed journal headers and lines are immutable.
-- - Corrections are separate linked reversal/adjustment journals.
-- - PostgreSQL superusers/database owners can always perform privileged maintenance; protect backups
--   and restrict ownership/DDL privileges.

BEGIN;

DO $$
BEGIN
    IF current_database() <> 'vryx_einvoice_ap' THEN
        RAISE EXCEPTION 'Wrong database: %. Connect to vryx_einvoice_ap and rerun.', current_database();
    END IF;
    IF to_regclass('public.ap_invoice_summary') IS NULL THEN
        RAISE EXCEPTION 'Required source table public.AP_INVOICE_SUMMARY was not found. No journal objects were installed.';
    END IF;
    IF NOT EXISTS (
        SELECT 1
        FROM information_schema.columns
        WHERE table_schema='public'
          AND table_name='ap_invoice_summary'
          AND column_name IN ('posting_status','status','invoice_status','processing_status')
    ) THEN
        RAISE EXCEPTION 'AP_INVOICE_SUMMARY has no recognized posting/status column. Inspect schema before applying this migration.';
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_schema='public' AND table_name='ap_invoice_summary' AND column_name='invoice_id'
    ) THEN
        RAISE EXCEPTION 'AP_INVOICE_SUMMARY.invoice_id was not found. Inspect the live primary key before applying this migration.';
    END IF;
END $$;

CREATE SCHEMA IF NOT EXISTS ap_accounting;
COMMENT ON SCHEMA ap_accounting IS 'Additive modular AP journal rules, journal records, configuration and audit objects for VRYX AP.';

CREATE TABLE IF NOT EXISTS ap_accounting.schema_migrations (
    version_no INTEGER PRIMARY KEY,
    description TEXT NOT NULL,
    installed_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp()
);

CREATE TABLE IF NOT EXISTS ap_accounting.rule_modules (
    module_code TEXT PRIMARY KEY,
    module_name TEXT NOT NULL,
    scope_description TEXT NOT NULL,
    rule_payload JSONB NOT NULL DEFAULT '{}'::jsonb,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp()
);

CREATE TABLE IF NOT EXISTS ap_accounting.rule_versions (
    rule_version_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    module_code TEXT NOT NULL REFERENCES ap_accounting.rule_modules(module_code) ON DELETE RESTRICT,
    version_no INTEGER NOT NULL CHECK (version_no > 0),
    effective_from DATE NOT NULL DEFAULT CURRENT_DATE,
    effective_to DATE,
    rule_title TEXT NOT NULL,
    debit_rule TEXT,
    credit_rule TEXT,
    evidence_requirements JSONB NOT NULL DEFAULT '[]'::jsonb,
    validation_rules JSONB NOT NULL DEFAULT '[]'::jsonb,
    rule_payload JSONB NOT NULL DEFAULT '{}'::jsonb,
    approved_by TEXT,
    approved_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    CONSTRAINT uq_rule_module_version UNIQUE(module_code, version_no),
    CONSTRAINT ck_rule_effective_dates CHECK (effective_to IS NULL OR effective_to >= effective_from)
);

CREATE TABLE IF NOT EXISTS ap_accounting.coa_accounts (
    account_code TEXT PRIMARY KEY,
    account_name TEXT NOT NULL,
    account_type TEXT NOT NULL CHECK (account_type IN
      ('ASSET','LIABILITY','EQUITY','REVENUE','EXPENSE','CONTRA_ASSET','CONTRA_LIABILITY')),
    parent_account_code TEXT REFERENCES ap_accounting.coa_accounts(account_code) ON DELETE RESTRICT,
    is_control_account BOOLEAN NOT NULL DEFAULT FALSE,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    currency_code CHAR(3),
    created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp()
);
COMMENT ON TABLE ap_accounting.coa_accounts IS 'Import the company-approved Chart of Accounts here. No account codes are invented by this migration.';

CREATE TABLE IF NOT EXISTS ap_accounting.payment_methods (
    payment_method_code TEXT PRIMARY KEY,
    payment_method_name TEXT NOT NULL,
    settlement_account_code TEXT REFERENCES ap_accounting.coa_accounts(account_code) ON DELETE RESTRICT,
    evidence_required TEXT[] NOT NULL DEFAULT ARRAY[]::TEXT[],
    requires_review_if_ambiguous BOOLEAN NOT NULL DEFAULT TRUE,
    is_active BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE TABLE IF NOT EXISTS ap_accounting.vat_treatments (
    vat_code TEXT PRIMARY KEY,
    vat_description TEXT NOT NULL,
    treatment_type TEXT NOT NULL CHECK (treatment_type IN
      ('STANDARD_RATED','ZERO_RATED','EXEMPT','OUT_OF_SCOPE','BLOCKED','PARTIAL_RECOVERY',
       'REVERSE_CHARGE','IMPORT_VAT','NON_RECOVERABLE','CREDIT_NOTE_ADJUSTMENT')),
    configured_rate NUMERIC(9,6),
    recoverability_percent NUMERIC(9,6),
    requires_tax_review BOOLEAN NOT NULL DEFAULT FALSE,
    evidence_required TEXT[] NOT NULL DEFAULT ARRAY[]::TEXT[],
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    CONSTRAINT ck_vat_rate_range CHECK (configured_rate IS NULL OR configured_rate BETWEEN 0 AND 100),
    CONSTRAINT ck_vat_recovery_range CHECK (recoverability_percent IS NULL OR recoverability_percent BETWEEN 0 AND 100)
);
COMMENT ON TABLE ap_accounting.vat_treatments IS 'VAT classifications only; statutory rates and recoverability must be configured/verified, not inferred by the LLM.';

CREATE TABLE IF NOT EXISTS ap_accounting.journal_headers (
    journal_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    journal_number TEXT NOT NULL UNIQUE,
    source_invoice_id TEXT NOT NULL,
    source_invoice_table TEXT NOT NULL DEFAULT 'public.AP_INVOICE_SUMMARY',
    source_supplier_name TEXT,
    source_invoice_number TEXT,
    source_document_type TEXT NOT NULL DEFAULT 'SUPPLIER_INVOICE',
    journal_purpose TEXT NOT NULL DEFAULT 'AP_INITIAL_RECOGNITION',
    source_revision INTEGER NOT NULL DEFAULT 1 CHECK (source_revision > 0),
    posting_date DATE NOT NULL,
    accounting_period TEXT,
    currency_code CHAR(3) NOT NULL DEFAULT 'AED',
    exchange_rate NUMERIC(20,10) NOT NULL DEFAULT 1 CHECK (exchange_rate > 0),
    payment_method_code TEXT REFERENCES ap_accounting.payment_methods(payment_method_code) ON DELETE RESTRICT,
    payment_evidence_reference TEXT,
    journal_status TEXT NOT NULL DEFAULT 'DRAFT'
      CHECK (journal_status IN ('DRAFT','VALIDATED','POSTED','REVERSED','VOID')),
    total_debit NUMERIC(20,6) NOT NULL DEFAULT 0 CHECK (total_debit >= 0),
    total_credit NUMERIC(20,6) NOT NULL DEFAULT 0 CHECK (total_credit >= 0),
    narration TEXT,
    original_journal_id BIGINT REFERENCES ap_accounting.journal_headers(journal_id) ON DELETE RESTRICT,
    reversal_of_journal_id BIGINT REFERENCES ap_accounting.journal_headers(journal_id) ON DELETE RESTRICT,
    idempotency_key TEXT NOT NULL UNIQUE,
    created_by TEXT NOT NULL DEFAULT CURRENT_USER,
    created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    validated_by TEXT,
    validated_at TIMESTAMPTZ,
    posted_by TEXT,
    posted_at TIMESTAMPTZ,
    CONSTRAINT uq_source_journal_purpose_revision
      UNIQUE(source_invoice_id, journal_purpose, source_revision),
    CONSTRAINT ck_reversal_link CHECK (
      (journal_purpose NOT IN ('REVERSAL','ADJUSTMENT')) OR original_journal_id IS NOT NULL
    )
);

CREATE INDEX IF NOT EXISTS ix_journal_headers_source_invoice
    ON ap_accounting.journal_headers(source_invoice_id);
CREATE INDEX IF NOT EXISTS ix_journal_headers_posting_date
    ON ap_accounting.journal_headers(posting_date);
CREATE INDEX IF NOT EXISTS ix_journal_headers_status
    ON ap_accounting.journal_headers(journal_status);

CREATE TABLE IF NOT EXISTS ap_accounting.journal_lines (
    journal_line_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    journal_id BIGINT NOT NULL REFERENCES ap_accounting.journal_headers(journal_id) ON DELETE RESTRICT,
    line_number INTEGER NOT NULL CHECK (line_number > 0),
    account_code TEXT NOT NULL REFERENCES ap_accounting.coa_accounts(account_code) ON DELETE RESTRICT,
    account_name_snapshot TEXT NOT NULL,
    debit_amount NUMERIC(20,6) NOT NULL DEFAULT 0 CHECK (debit_amount >= 0),
    credit_amount NUMERIC(20,6) NOT NULL DEFAULT 0 CHECK (credit_amount >= 0),
    vat_code TEXT REFERENCES ap_accounting.vat_treatments(vat_code) ON DELETE RESTRICT,
    vat_amount NUMERIC(20,6) NOT NULL DEFAULT 0 CHECK (vat_amount >= 0),
    supplier_reference TEXT,
    cost_centre TEXT,
    project_code TEXT,
    line_description TEXT,
    narration TEXT,
    source_line_reference TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    CONSTRAINT uq_journal_line_number UNIQUE(journal_id, line_number),
    CONSTRAINT ck_exactly_one_side CHECK (
      (debit_amount > 0 AND credit_amount = 0) OR
      (credit_amount > 0 AND debit_amount = 0)
    )
);
CREATE INDEX IF NOT EXISTS ix_journal_lines_account ON ap_accounting.journal_lines(account_code);

CREATE TABLE IF NOT EXISTS ap_accounting.journal_audit (
    audit_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    journal_id BIGINT NOT NULL REFERENCES ap_accounting.journal_headers(journal_id) ON DELETE RESTRICT,
    event_type TEXT NOT NULL CHECK (event_type IN
      ('CREATED','VALIDATED','POSTED','REVERSAL_CREATED','ADJUSTMENT_CREATED','REJECTED','EXCEPTION')),
    actor TEXT NOT NULL DEFAULT CURRENT_USER,
    event_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    reason TEXT,
    event_payload JSONB NOT NULL DEFAULT '{}'::jsonb
);
CREATE INDEX IF NOT EXISTS ix_journal_audit_journal ON ap_accounting.journal_audit(journal_id, event_at);

CREATE TABLE IF NOT EXISTS ap_accounting.accounting_periods (
    period_code TEXT PRIMARY KEY,
    period_start DATE NOT NULL,
    period_end DATE NOT NULL,
    period_status TEXT NOT NULL DEFAULT 'OPEN' CHECK (period_status IN ('OPEN','CLOSED','LOCKED')),
    closed_by TEXT,
    closed_at TIMESTAMPTZ,
    CHECK (period_end >= period_start)
);

CREATE OR REPLACE FUNCTION ap_accounting.source_invoice_status(p_invoice_id TEXT)
RETURNS TEXT
LANGUAGE plpgsql
AS $$
DECLARE
    v_row JSONB;
    v_status TEXT;
BEGIN
    EXECUTE 'SELECT to_jsonb(s) FROM public.ap_invoice_summary s WHERE s.invoice_id::text = $1'
       INTO v_row USING p_invoice_id;
    IF v_row IS NULL THEN
       RAISE EXCEPTION 'Source invoice % does not exist in public.AP_INVOICE_SUMMARY.', p_invoice_id;
    END IF;
    v_status := COALESCE(v_row->>'posting_status', v_row->>'status',
                         v_row->>'invoice_status', v_row->>'processing_status');
    IF v_status IS NULL THEN
       RAISE EXCEPTION 'No readable source posting status found for invoice %.', p_invoice_id;
    END IF;
    RETURN UPPER(BTRIM(v_status));
END $$;

CREATE OR REPLACE FUNCTION ap_accounting.enforce_journal_source_posted()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
DECLARE v_status TEXT;
BEGIN
    IF NEW.journal_status IN ('VALIDATED','POSTED') THEN
       v_status := ap_accounting.source_invoice_status(NEW.source_invoice_id);
       IF v_status <> 'POSTED' THEN
          RAISE EXCEPTION 'Journal cannot be validated/posted. Source invoice % status is %, not POSTED.',
             NEW.source_invoice_id, v_status;
       END IF;
    END IF;
    RETURN NEW;
END $$;

DROP TRIGGER IF EXISTS trg_journal_source_posted ON ap_accounting.journal_headers;
CREATE TRIGGER trg_journal_source_posted
BEFORE INSERT OR UPDATE OF journal_status, source_invoice_id
ON ap_accounting.journal_headers
FOR EACH ROW EXECUTE FUNCTION ap_accounting.enforce_journal_source_posted();

CREATE OR REPLACE FUNCTION ap_accounting.validate_journal_balance()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
DECLARE
    v_journal_id BIGINT;
    v_status TEXT;
    v_debit NUMERIC(20,6);
    v_credit NUMERIC(20,6);
    v_header_debit NUMERIC(20,6);
    v_header_credit NUMERIC(20,6);
BEGIN
    IF TG_OP = 'DELETE' THEN
       v_journal_id := OLD.journal_id;
    ELSE
       v_journal_id := NEW.journal_id;
    END IF;
    SELECT journal_status, total_debit, total_credit
      INTO v_status, v_header_debit, v_header_credit
      FROM ap_accounting.journal_headers WHERE journal_id = v_journal_id;
    IF v_status IN ('VALIDATED','POSTED') THEN
       SELECT COALESCE(SUM(debit_amount),0), COALESCE(SUM(credit_amount),0)
         INTO v_debit, v_credit
         FROM ap_accounting.journal_lines WHERE journal_id = v_journal_id;
       IF ROUND(v_debit,2) <> ROUND(v_credit,2) OR
          ROUND(v_header_debit,2) <> ROUND(v_debit,2) OR
          ROUND(v_header_credit,2) <> ROUND(v_credit,2) THEN
          RAISE EXCEPTION 'Journal % is unbalanced or header totals do not match lines. Debit %, credit %.',
             v_journal_id, v_debit, v_credit;
       END IF;
       IF v_debit = 0 OR v_credit = 0 THEN
          RAISE EXCEPTION 'Journal % must contain non-zero debit and credit totals.', v_journal_id;
       END IF;
    END IF;
    RETURN NULL;
END $$;

DROP TRIGGER IF EXISTS trg_journal_balance_header ON ap_accounting.journal_headers;
CREATE CONSTRAINT TRIGGER trg_journal_balance_header
AFTER INSERT OR UPDATE ON ap_accounting.journal_headers
DEFERRABLE INITIALLY DEFERRED
FOR EACH ROW EXECUTE FUNCTION ap_accounting.validate_journal_balance();

DROP TRIGGER IF EXISTS trg_journal_balance_lines ON ap_accounting.journal_lines;
CREATE CONSTRAINT TRIGGER trg_journal_balance_lines
AFTER INSERT OR UPDATE OR DELETE ON ap_accounting.journal_lines
DEFERRABLE INITIALLY DEFERRED
FOR EACH ROW EXECUTE FUNCTION ap_accounting.validate_journal_balance();

CREATE OR REPLACE FUNCTION ap_accounting.protect_posted_journal()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
DECLARE
    v_status TEXT;
    v_journal_id BIGINT;
BEGIN
    IF TG_OP = 'DELETE' THEN
       v_journal_id := OLD.journal_id;
    ELSE
       v_journal_id := NEW.journal_id;
    END IF;

    IF TG_TABLE_NAME = 'journal_headers' THEN
       IF TG_OP <> 'INSERT' THEN
          v_status := OLD.journal_status;
       END IF;
    ELSE
       SELECT journal_status INTO v_status
         FROM ap_accounting.journal_headers WHERE journal_id = v_journal_id;
       IF TG_OP = 'UPDATE' THEN
          IF EXISTS (SELECT 1 FROM ap_accounting.journal_headers
                     WHERE journal_id = OLD.journal_id
                       AND journal_status IN ('POSTED','REVERSED')) THEN
             RAISE EXCEPTION 'Posted/reversed journal lines are immutable. Create a linked reversal or adjustment journal.';
          END IF;
       END IF;
    END IF;

    IF v_status IN ('POSTED','REVERSED') THEN
       RAISE EXCEPTION 'Posted/reversed journal records are immutable. Create a linked reversal or adjustment journal.';
    END IF;
    IF TG_OP = 'DELETE' THEN RETURN OLD; ELSE RETURN NEW; END IF;
END $$;

DROP TRIGGER IF EXISTS trg_protect_posted_journal_header ON ap_accounting.journal_headers;
CREATE TRIGGER trg_protect_posted_journal_header
BEFORE UPDATE OR DELETE ON ap_accounting.journal_headers
FOR EACH ROW EXECUTE FUNCTION ap_accounting.protect_posted_journal();

DROP TRIGGER IF EXISTS trg_protect_posted_journal_lines ON ap_accounting.journal_lines;
CREATE TRIGGER trg_protect_posted_journal_lines
BEFORE INSERT OR UPDATE OR DELETE ON ap_accounting.journal_lines
FOR EACH ROW EXECUTE FUNCTION ap_accounting.protect_posted_journal();

CREATE OR REPLACE FUNCTION ap_accounting.protect_posted_source_invoice()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
DECLARE v_status TEXT;
BEGIN
    v_status := UPPER(BTRIM(COALESCE(
       to_jsonb(OLD)->>'posting_status',
       to_jsonb(OLD)->>'status',
       to_jsonb(OLD)->>'invoice_status',
       to_jsonb(OLD)->>'processing_status'
    )));
    IF v_status = 'POSTED' THEN
       RAISE EXCEPTION 'POSTED invoice % is immutable. Do not delete or alter it; create a linked reversal/adjustment transaction.',
          COALESCE(to_jsonb(OLD)->>'invoice_id','(unknown)');
    END IF;
    IF TG_OP = 'DELETE' THEN RETURN OLD; ELSE RETURN NEW; END IF;
END $$;

DROP TRIGGER IF EXISTS trg_protect_posted_ap_invoice ON public.ap_invoice_summary;
CREATE TRIGGER trg_protect_posted_ap_invoice
BEFORE UPDATE OR DELETE ON public.ap_invoice_summary
FOR EACH ROW EXECUTE FUNCTION ap_accounting.protect_posted_source_invoice();

CREATE OR REPLACE FUNCTION ap_accounting.reject_audit_mutation()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    RAISE EXCEPTION 'Journal audit is append-only; UPDATE/DELETE is prohibited.';
END $$;
DROP TRIGGER IF EXISTS trg_journal_audit_immutable ON ap_accounting.journal_audit;
CREATE TRIGGER trg_journal_audit_immutable
BEFORE UPDATE OR DELETE ON ap_accounting.journal_audit
FOR EACH ROW EXECUTE FUNCTION ap_accounting.reject_audit_mutation();

-- Seed modular rule categories. Detailed rule text is maintained in the companion Excel library.
INSERT INTO ap_accounting.rule_modules(module_code,module_name,scope_description,rule_payload) VALUES
('JRM-01','Purchase & Expense Recognition','Supplier invoice recognition and line-level expense/asset classification','{"principle":"Debit relevant line-classified expense, inventory, asset or prepaid accounts; separate eligible Input VAT; credit AP or evidenced settlement."}'),
('JRM-02','Payment Methods','Cash, debit card, bank transfer, cheque, credit card, petty cash, COD, wallet, unpaid AP, employee-paid and advances','{"principle":"Credit the actual settlement liability/asset account supported by evidence; never infer card type from brand alone."}'),
('JRM-03','VAT Treatment','Standard, zero-rated, exempt, out-of-scope, blocked, partial, reverse charge, import and credit-note adjustments','{"principle":"Deterministic tax calculations and eligibility; no LLM-invented rates, amounts, TRNs or tax eligibility."}'),
('JRM-04','Inventory','Inventory purchases and stock recognition','{"principle":"Debit Inventory; expense on sale/consumption under inventory policy."}'),
('JRM-05','Fixed Assets','Capital purchases','{"principle":"Debit approved fixed asset account; do not classify capital assets as operating expenses."}'),
('JRM-06','Prepayments & Advances','Supplier advances and prepaid services','{"principle":"Debit Supplier Advances/Prepayments; recognize expense when goods/services are received or benefit consumed."}'),
('JRM-07','Accruals','Expense incurred before invoice','{"principle":"Debit expense and credit accrued expenses; reverse/reclassify on invoice to avoid duplicate recognition."}'),
('JRM-08','Supplier Returns & Credit Notes','Returns, refunds, credit notes and offsets','{"principle":"Use actual refund/offset evidence; adjust Input VAT only with legally sufficient tax evidence; link original invoice."}'),
('JRM-09','Credit Card Lifecycle','Credit card purchases, statement settlements, fees and disputes','{"principle":"Purchase credits Credit Card Payable; settlement debits Credit Card Payable and credits Cash in Bank."}'),
('JRM-10','Discounts, Fees & FX','Discounts, bank/card/gateway fees and exchange differences','{"principle":"Use supporting supplier/financial documents and approved FX policy."}'),
('JRM-11','Reversals & Adjustments','Corrections to posted journals','{"principle":"Never delete or rewrite posted transactions; create linked reversal/adjustment journal."}'),
('JRM-12','Validation & Exceptions','Balance, duplicate, COA, VAT, evidence, period and approval checks','{"principle":"Only POSTED source invoices can produce finalized journals; debit must equal credit; unresolved exceptions block finalization."}')
ON CONFLICT (module_code) DO UPDATE
SET module_name=EXCLUDED.module_name,
    scope_description=EXCLUDED.scope_description,
    rule_payload=EXCLUDED.rule_payload,
    updated_at=clock_timestamp();

INSERT INTO ap_accounting.payment_methods(payment_method_code,payment_method_name,evidence_required) VALUES
('CASH','Cash',ARRAY['cash receipt','cash voucher']),
('DEBIT_CARD','Debit Card',ARRAY['debit-card evidence','bank statement']),
('BANK_TRANSFER','Bank Transfer',ARRAY['bank transaction reference','beneficiary evidence']),
('CHEQUE','Cheque',ARRAY['cheque copy','bank/clearing evidence']),
('CREDIT_CARD','Credit Card',ARRAY['card transaction','card statement']),
('PETTY_CASH','Petty Cash',ARRAY['petty-cash voucher','custodian evidence']),
('COD','Cash on Delivery',ARRAY['delivery receipt','cash/bank settlement evidence']),
('GATEWAY_WALLET','Payment Gateway / Wallet',ARRAY['gateway statement','settlement payout']),
('UNPAID_AP','Unpaid Supplier Invoice',ARRAY['supplier invoice','payment terms']),
('EMPLOYEE_PAID','Employee Paid',ARRAY['employee claim','payment evidence']),
('SUPPLIER_ADVANCE','Supplier Advance',ARRAY['advance request','payment evidence'])
ON CONFLICT (payment_method_code) DO NOTHING;

INSERT INTO ap_accounting.vat_treatments(vat_code,vat_description,treatment_type,requires_tax_review,evidence_required) VALUES
('VAT_STD','Standard-rated purchase','STANDARD_RATED',FALSE,ARRAY['valid tax invoice','VAT arithmetic']),
('VAT_ZERO','Zero-rated purchase','ZERO_RATED',FALSE,ARRAY['tax invoice','classification evidence']),
('VAT_EXEMPT','Exempt purchase','EXEMPT',FALSE,ARRAY['tax invoice','classification evidence']),
('VAT_OOS','Out-of-scope purchase','OUT_OF_SCOPE',TRUE,ARRAY['place/supply evidence']),
('VAT_BLOCKED','Blocked/nonrecoverable input VAT','BLOCKED',TRUE,ARRAY['tax invoice','business-purpose evidence']),
('VAT_PARTIAL','Partial input VAT recovery','PARTIAL_RECOVERY',TRUE,ARRAY['tax invoice','approved recovery calculation']),
('VAT_RC','Reverse-charge transaction','REVERSE_CHARGE',TRUE,ARRAY['supply/import evidence','tax-period support']),
('VAT_IMPORT','Import VAT','IMPORT_VAT',TRUE,ARRAY['customs declaration','import VAT evidence']),
('VAT_NREC','Nonrecoverable VAT','NON_RECOVERABLE',TRUE,ARRAY['tax invoice','approved policy']),
('VAT_CN_ADJ','Credit note VAT adjustment','CREDIT_NOTE_ADJUSTMENT',TRUE,ARRAY['valid tax credit note','original invoice reference'])
ON CONFLICT (vat_code) DO NOTHING;

INSERT INTO ap_accounting.schema_migrations(version_no,description)
VALUES (1,'Initial modular AP journal rules library, journal records, posted locks, balance controls and append-only audit')
ON CONFLICT (version_no) DO NOTHING;

COMMIT;

-- POST-INSTALL VERIFICATION (read-only):
-- SELECT current_database();
-- SELECT module_code,module_name,is_active FROM ap_accounting.rule_modules ORDER BY module_code;
-- SELECT payment_method_code,payment_method_name FROM ap_accounting.payment_methods ORDER BY payment_method_code;
-- SELECT vat_code,treatment_type,configured_rate,recoverability_percent FROM ap_accounting.vat_treatments ORDER BY vat_code;
-- SELECT table_name FROM information_schema.tables WHERE table_schema='ap_accounting' ORDER BY table_name;
--
-- OPERATIONAL NOTES:
-- - Import the approved Chart of Accounts into ap_accounting.coa_accounts before journal lines are accepted.
-- - Map actual bank/card/clearing accounts in payment_methods.settlement_account_code.
-- - Configure VAT rates/recoverability only after UAE tax review.
-- - The SQL migration creates rule modules and accounting structures; it does not connect to the app or auto-post.
-- - AP data alone is insufficient for complete financial statements or Output VAT reporting. Integrate GL,
--   opening balances, sales/AR and other accounting sources for complete reports.
