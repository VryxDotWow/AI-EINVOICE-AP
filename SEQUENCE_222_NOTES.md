# VRYX E-INVOICING AP V4 — Sequence 222

## Purpose
Add the first non-destructive accounting journal foundation to the supplied V4 baseline.

## New files only
- `database/migrations/222_ap_journal_foundation.sql`
- `backend/ap_journal_engine.py`
- `tests/test_ap_journal_engine.py`

## Included
- Chart-of-accounts master table (empty; no account codes invented).
- Approval-controlled company COA, VAT recovery and posting policy configuration.
- Payment-to-ledger account mapping (empty until configured).
- Journal header, line and audit tables.
- Database triggers protecting posted invoices and posted journals against ordinary application updates/deletes.
- Balance validation before a journal can become POSTED.
- Read-only accounting readiness checks requiring approved line GL codes, approved COA/VAT policy, VAT treatment for every line rate and a settlement account mapping.

## Not enabled
- No invoice is posted by this sequence.
- No HTTP POSTED route is connected.
- No company COA, bank accounts, VAT recovery percentages or settlement accounts are invented.
- No existing application files, OCR, TXT-first extraction, supplier recognition, frontend, workbook, `.env` or live database are changed.
- The SQL migration has not been executed.

## Required before production posting
1. Review the migration against the live PostgreSQL schema and take a verified database backup.
2. Populate and approve the actual company COA.
3. Approve VAT treatment and recovery by applicable tax category/rate.
4. Map Cash, Cash in Bank, Credit Card Payable, Accounts Payable and any other settlement accounts.
5. Implement and authorize the final POSTED API workflow using the existing approval/security model.
6. Integrate Journal Entries into the existing workbook refresh process without adding a worksheet unless separately authorized.
7. Run PostgreSQL integration tests and Windows acceptance tests.

## Validation
- Python syntax compilation passed.
- Six focused pure-function tests passed.
- PostgreSQL migration, trigger behavior and Windows application behavior have not been tested.

## Baseline
User-supplied archive: `AI-VRYX-EINVOICING-V4-20261204_025512 - Copy.zip`
Latest included UI sequence note: 221.
