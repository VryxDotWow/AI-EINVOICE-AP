-- VRYX UAE Bank Directory + Bank Account and Credit Card Master
-- Directory sourced from CBUAE Register, October 2026.
-- CBUAE listing does NOT mean each institution offers corporate credit cards.
-- Confirm current product availability before activating a credit-card record.
CREATE SCHEMA IF NOT EXISTS ap_accounting;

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
 source_as_of DATE NOT NULL DEFAULT DATE '2026-10-01'
);

CREATE TABLE IF NOT EXISTS ap_accounting.bank_account_master (
 bank_account_id VARCHAR(40) PRIMARY KEY,
 bank_id VARCHAR(30) NOT NULL REFERENCES ap_accounting.uae_bank_directory(bank_id),
 account_name VARCHAR(150) NOT NULL,
 account_type VARCHAR(30) NOT NULL,
 currency CHAR(3) NOT NULL,
 masked_account_iban VARCHAR(40),
 gl_account_code VARCHAR(60),
 opening_balance NUMERIC(18,2),
 opening_balance_date DATE,
 is_active BOOLEAN NOT NULL DEFAULT FALSE,
 notes TEXT
);

CREATE TABLE IF NOT EXISTS ap_accounting.credit_card_master (
 card_id VARCHAR(40) PRIMARY KEY,
 bank_id VARCHAR(30) NOT NULL REFERENCES ap_accounting.uae_bank_directory(bank_id),
 bank_account_id VARCHAR(40) NULL REFERENCES ap_accounting.bank_account_master(bank_account_id),
 card_product VARCHAR(150),
 card_type VARCHAR(30) NOT NULL,
 cardholder_department VARCHAR(150),
 masked_card_number VARCHAR(30) NOT NULL,
 currency CHAR(3) NOT NULL DEFAULT 'AED',
 credit_limit NUMERIC(18,2),
 gl_account_code VARCHAR(60),
 statement_closing_day SMALLINT CHECK (statement_closing_day BETWEEN 1 AND 31),
 payment_due_day SMALLINT CHECK (payment_due_day BETWEEN 1 AND 31),
 status VARCHAR(20) NOT NULL DEFAULT 'DRAFT'
   CHECK (status IN ('DRAFT','ACTIVE','SUSPENDED','CLOSED')),
 notes TEXT,
 CHECK (masked_card_number LIKE '%*%')
);

-- No PAN, CVV, PIN, OTP or online banking credentials are stored.
-- No credit card GL accounts are auto-created for unused banks.
