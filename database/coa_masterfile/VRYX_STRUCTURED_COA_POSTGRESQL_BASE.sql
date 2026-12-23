-- VRYX Structured Chart of Accounts — PostgreSQL template
-- Proposed generic COA. Review and adapt before production use.
-- No opening balances or actual company codes are asserted.

CREATE SCHEMA IF NOT EXISTS ap_accounting;

CREATE TABLE IF NOT EXISTS ap_accounting.coa_main_group (
    gl_main_code VARCHAR(10) PRIMARY KEY,
    main_description VARCHAR(150) NOT NULL,
    account_type VARCHAR(30) NOT NULL CHECK (account_type IN
      ('ASSET','LIABILITY','EQUITY','REVENUE','EXPENSE')),
    financial_statement VARCHAR(20) NOT NULL CHECK (financial_statement IN
      ('BALANCE_SHEET','INCOME_STATEMENT'))
);

CREATE TABLE IF NOT EXISTS ap_accounting.coa_subaccount (
    gl_main_code VARCHAR(10) NOT NULL REFERENCES ap_accounting.coa_main_group(gl_main_code),
    gl_subcode VARCHAR(10) NOT NULL,
    gl_description VARCHAR(200) NOT NULL,
    account_type VARCHAR(30) NOT NULL CHECK (account_type IN
      ('ASSET','LIABILITY','EQUITY','REVENUE','EXPENSE','CONTRA_REVENUE')),
    normal_balance VARCHAR(6) NOT NULL CHECK (normal_balance IN ('DEBIT','CREDIT')),
    financial_statement VARCHAR(20) NOT NULL CHECK (financial_statement IN
      ('BALANCE_SHEET','INCOME_STATEMENT')),
    statement_section VARCHAR(100) NOT NULL,
    is_control_account BOOLEAN NOT NULL DEFAULT FALSE,
    approval_status VARCHAR(20) NOT NULL DEFAULT 'DRAFT' CHECK (approval_status IN
      ('DRAFT','REVIEW_REQUIRED','APPROVED','REJECTED')),
    accounting_notes TEXT NULL,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (gl_main_code, gl_subcode)
);

CREATE OR REPLACE VIEW ap_accounting.v_coa_full_codes AS
SELECT
  m.gl_main_code,
  s.gl_subcode,
  m.gl_main_code || '-' || s.gl_subcode AS full_gl_code,
  s.gl_description,
  s.account_type,
  s.normal_balance,
  s.financial_statement,
  s.statement_section,
  s.is_control_account,
  s.approval_status,
  s.is_active
FROM ap_accounting.coa_main_group m
JOIN ap_accounting.coa_subaccount s USING (gl_main_code);

-- Import the reviewed Excel COA into these two tables.
-- Keep all imported rows in DRAFT until reviewed and approved.
-- Do not load this proposed template into production without company review.
