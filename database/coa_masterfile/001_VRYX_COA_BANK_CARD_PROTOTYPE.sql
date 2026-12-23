-- VRYX Structured COA + UAE Bank / Card Master — PROTOTYPE
-- This script is additive and intended for review/testing only.
-- It does NOT connect to or execute against a live database.
-- Bank directory membership does not prove a bank issues a particular card network/product.
-- All proposed COA rows are DRAFT. Verify company chart, bank product and contractual settlement.
BEGIN;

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
    is_active BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (gl_main_code, gl_subcode)
);

CREATE TABLE IF NOT EXISTS ap_accounting.uae_bank_directory (
    bank_id VARCHAR(30) PRIMARY KEY,
    institution_name VARCHAR(200) NOT NULL,
    institution_class VARCHAR(40) NOT NULL,
    institution_category VARCHAR(80) NOT NULL,
    head_office_emirate VARCHAR(60),
    credit_card_issuer_status VARCHAR(20) NOT NULL DEFAULT 'TO_VERIFY'
      CHECK (credit_card_issuer_status IN ('YES','NO','TO_VERIFY')),
    company_uses_bank BOOLEAN NOT NULL DEFAULT FALSE,
    is_active BOOLEAN NOT NULL DEFAULT FALSE,
    source_name VARCHAR(100) NOT NULL DEFAULT 'CBUAE Register',
    source_as_of DATE
);

CREATE TABLE IF NOT EXISTS ap_accounting.bank_account_master (
    bank_account_id VARCHAR(40) PRIMARY KEY,
    bank_id VARCHAR(30) NOT NULL REFERENCES ap_accounting.uae_bank_directory(bank_id),
    account_name VARCHAR(150) NOT NULL,
    account_type VARCHAR(30) NOT NULL,
    currency CHAR(3) NOT NULL,
    masked_account_iban VARCHAR(40),
    gl_main_code VARCHAR(10),
    gl_subcode VARCHAR(10),
    opening_balance NUMERIC(18,2),
    opening_balance_date DATE,
    is_active BOOLEAN NOT NULL DEFAULT FALSE,
    notes TEXT,
    FOREIGN KEY (gl_main_code, gl_subcode)
      REFERENCES ap_accounting.coa_subaccount(gl_main_code, gl_subcode)
);

CREATE TABLE IF NOT EXISTS ap_accounting.credit_card_master (
    card_id VARCHAR(40) PRIMARY KEY,
    bank_id VARCHAR(30) NOT NULL REFERENCES ap_accounting.uae_bank_directory(bank_id),
    card_product VARCHAR(150),
    card_type VARCHAR(30) NOT NULL CHECK (card_type IN
      ('CREDIT','DEBIT','PREPAID','TRANSIT','CORPORATE_EXPENSE','WALLET','OTHER')),
    card_network VARCHAR(30) NOT NULL DEFAULT 'OTHER' CHECK (card_network IN
      ('VISA','MASTERCARD','AMEX','OTHER','NOL','NOT_APPLICABLE')),
    cardholder_department VARCHAR(150),
    masked_card_number VARCHAR(30) NOT NULL,
    currency CHAR(3) NOT NULL DEFAULT 'AED',
    credit_limit NUMERIC(18,2),
    funding_settlement_type VARCHAR(40),
    linked_bank_account_id VARCHAR(40) REFERENCES ap_accounting.bank_account_master(bank_account_id),
    gl_main_code VARCHAR(10),
    gl_subcode VARCHAR(10),
    product_availability_verified BOOLEAN NOT NULL DEFAULT FALSE,
    statement_closing_day SMALLINT CHECK (statement_closing_day BETWEEN 1 AND 31),
    payment_due_day SMALLINT CHECK (payment_due_day BETWEEN 1 AND 31),
    status VARCHAR(20) NOT NULL DEFAULT 'DRAFT'
      CHECK (status IN ('DRAFT','ACTIVE','SUSPENDED','CLOSED')),
    notes TEXT,
    FOREIGN KEY (gl_main_code, gl_subcode)
      REFERENCES ap_accounting.coa_subaccount(gl_main_code, gl_subcode),
    CHECK (masked_card_number LIKE '%*%'),
    CHECK (
      (card_type = 'DEBIT' AND linked_bank_account_id IS NOT NULL)
      OR card_type <> 'DEBIT'
    )
);

-- Parent groups used by the prototype card examples.
INSERT INTO ap_accounting.coa_main_group
(gl_main_code, main_description, account_type, financial_statement)
VALUES
 ('1000','Cash and Bank Accounts','ASSET','BALANCE_SHEET'),
 ('1200','Prepaid Card / Stored Value Assets','ASSET','BALANCE_SHEET'),
 ('1210','Transit Stored Value Assets','ASSET','BALANCE_SHEET'),
 ('2000','Credit Card Payables','LIABILITY','BALANCE_SHEET'),
 ('2020','Other Card / Wallet Clearing Payables','LIABILITY','BALANCE_SHEET')
ON CONFLICT (gl_main_code) DO NOTHING;

-- Proposed bank/network credit-card liability accounts.
-- Network availability and legal issuer must be verified before approval.
INSERT INTO ap_accounting.coa_subaccount
(gl_main_code,gl_subcode,gl_description,account_type,normal_balance,
 financial_statement,statement_section,is_control_account,approval_status,accounting_notes,is_active)
VALUES
 ('2000','101','ENBD – VISA Credit Card Payable','LIABILITY','CREDIT','BALANCE_SHEET','Current Liabilities',TRUE,'DRAFT','Prototype example; verify the actual issuer, network and company card before approval.',FALSE),
 ('2000','102','ENBD – Mastercard Credit Card Payable','LIABILITY','CREDIT','BALANCE_SHEET','Current Liabilities',TRUE,'DRAFT','Prototype example; verify the actual issuer, network and company card before approval.',FALSE),
 ('2000','103','ENBD – American Express Credit Card Payable','LIABILITY','CREDIT','BALANCE_SHEET','Current Liabilities',TRUE,'DRAFT','Prototype example; verify the actual issuer, network and company card before approval.',FALSE),
 ('2000','104','FAB – VISA Credit Card Payable','LIABILITY','CREDIT','BALANCE_SHEET','Current Liabilities',TRUE,'DRAFT','Prototype example; verify the actual issuer, network and company card before approval.',FALSE),
 ('2000','105','FAB – Mastercard Credit Card Payable','LIABILITY','CREDIT','BALANCE_SHEET','Current Liabilities',TRUE,'DRAFT','Prototype example; verify the actual issuer, network and company card before approval.',FALSE),
 ('2000','106','ADCB – VISA Credit Card Payable','LIABILITY','CREDIT','BALANCE_SHEET','Current Liabilities',TRUE,'DRAFT','Prototype example; verify the actual issuer, network and company card before approval.',FALSE),
 ('2000','107','ADCB – Mastercard Credit Card Payable','LIABILITY','CREDIT','BALANCE_SHEET','Current Liabilities',TRUE,'DRAFT','Prototype example; verify the actual issuer, network and company card before approval.',FALSE),
 ('2000','108','Mashreq – VISA Credit Card Payable','LIABILITY','CREDIT','BALANCE_SHEET','Current Liabilities',TRUE,'DRAFT','Prototype example; verify the actual issuer, network and company card before approval.',FALSE),
 ('2000','109','Mashreq – Mastercard Credit Card Payable','LIABILITY','CREDIT','BALANCE_SHEET','Current Liabilities',TRUE,'DRAFT','Prototype example; verify the actual issuer, network and company card before approval.',FALSE),
 ('2000','110','DIB – VISA Credit Card Payable','LIABILITY','CREDIT','BALANCE_SHEET','Current Liabilities',TRUE,'DRAFT','Prototype example; verify the actual issuer, network and company card before approval.',FALSE),
 ('2000','111','DIB – Mastercard Credit Card Payable','LIABILITY','CREDIT','BALANCE_SHEET','Current Liabilities',TRUE,'DRAFT','Prototype example; verify the actual issuer, network and company card before approval.',FALSE),
 ('2000','112','Citi – VISA Credit Card Payable','LIABILITY','CREDIT','BALANCE_SHEET','Current Liabilities',TRUE,'DRAFT','Prototype example; verify the actual issuer, network and company card before approval.',FALSE),
 ('2000','113','Citi – Mastercard Credit Card Payable','LIABILITY','CREDIT','BALANCE_SHEET','Current Liabilities',TRUE,'DRAFT','Prototype example; verify the actual issuer, network and company card before approval.',FALSE),
 ('2000','114','Bank of Baroda – VISA Credit Card Payable','LIABILITY','CREDIT','BALANCE_SHEET','Current Liabilities',TRUE,'DRAFT','Prototype example; verify the actual issuer, network and company card before approval.',FALSE),
 ('2000','115','Bank of Baroda – Mastercard Credit Card Payable','LIABILITY','CREDIT','BALANCE_SHEET','Current Liabilities',TRUE,'DRAFT','Prototype example; verify the actual issuer, network and company card before approval.',FALSE),
 ('2000','116','Doha Bank – VISA Credit Card Payable','LIABILITY','CREDIT','BALANCE_SHEET','Current Liabilities',TRUE,'DRAFT','Prototype example; verify the actual issuer, network and company card before approval.',FALSE),
 ('2000','117','Doha Bank – Mastercard Credit Card Payable','LIABILITY','CREDIT','BALANCE_SHEET','Current Liabilities',TRUE,'DRAFT','Prototype example; verify the actual issuer, network and company card before approval.',FALSE),
 ('2000','118','HSBC – VISA Credit Card Payable','LIABILITY','CREDIT','BALANCE_SHEET','Current Liabilities',TRUE,'DRAFT','Prototype example; verify the actual issuer, network and company card before approval.',FALSE),
 ('2000','119','HSBC – Mastercard Credit Card Payable','LIABILITY','CREDIT','BALANCE_SHEET','Current Liabilities',TRUE,'DRAFT','Prototype example; verify the actual issuer, network and company card before approval.',FALSE),
 ('2000','120','Standard Chartered – VISA Credit Card Payable','LIABILITY','CREDIT','BALANCE_SHEET','Current Liabilities',TRUE,'DRAFT','Prototype example; verify the actual issuer, network and company card before approval.',FALSE),
 ('2000','121','Standard Chartered – Mastercard Credit Card Payable','LIABILITY','CREDIT','BALANCE_SHEET','Current Liabilities',TRUE,'DRAFT','Prototype example; verify the actual issuer, network and company card before approval.',FALSE),
 ('1200','101','Company-Funded Prepaid Card Balance – VISA','ASSET','DEBIT','BALANCE_SHEET','Current Assets',FALSE,'DRAFT','Confirm company ownership and prepaid contract.',FALSE),
 ('1200','102','Company-Funded Prepaid Card Balance – Mastercard','ASSET','DEBIT','BALANCE_SHEET','Current Assets',FALSE,'DRAFT','Confirm company ownership and prepaid contract.',FALSE),
 ('1200','103','Other Company-Funded Prepaid Card Balance','ASSET','DEBIT','BALANCE_SHEET','Current Assets',FALSE,'DRAFT','Confirm funding, ownership and product terms.',FALSE),
 ('1210','001','RTA NOL – Silver Stored Value','ASSET','DEBIT','BALANCE_SHEET','Current Assets',FALSE,'DRAFT','Transit stored value; not a bank credit-card liability.',FALSE),
 ('1210','002','RTA NOL – Gold Stored Value','ASSET','DEBIT','BALANCE_SHEET','Current Assets',FALSE,'DRAFT','Transit stored value; not a bank credit-card liability.',FALSE),
 ('1210','003','RTA NOL – Blue / Personal Stored Value','ASSET','DEBIT','BALANCE_SHEET','Current Assets',FALSE,'DRAFT','Transit stored value; not a bank credit-card liability.',FALSE),
 ('2020','001','Other Card / Wallet Clearing – Payable','LIABILITY','CREDIT','BALANCE_SHEET','Current Liabilities',TRUE,'DRAFT','Use only for a documented settlement payable.',FALSE)
ON CONFLICT (gl_main_code, gl_subcode) DO NOTHING;

-- Do not auto-create every possible bank/network pair.
-- Register only actual company cards. Debit cards post to their linked bank-account GL,
-- not to a credit-card payable account. NOL is a transit stored-value product, not Visa/Mastercard.
-- Never store full PAN, CVV, PIN, OTP or online-banking credentials.
-- Import the reviewed bank directory separately; keep issuer status TO_VERIFY until verified.
-- Keep all proposed COA rows DRAFT and inactive until authorized approval.

CREATE OR REPLACE VIEW ap_accounting.v_coa_full_codes AS
SELECT m.gl_main_code, s.gl_subcode,
       m.gl_main_code || '-' || s.gl_subcode AS full_gl_code,
       s.gl_description, s.account_type, s.normal_balance,
       s.financial_statement, s.statement_section,
       s.is_control_account, s.approval_status, s.is_active
FROM ap_accounting.coa_main_group m
JOIN ap_accounting.coa_subaccount s USING (gl_main_code);

COMMIT;

-- Prototype SQL only. Review and test in a non-production database first.
