# VRYX E-INVOICING AP V4 — Sequence 223
## AP Posting, GL/TB/Reports and Subsidiary Ledgers

### Base
- User-supplied V4 archive: `AI-VRYX-EINVOICING-V4-20261204_025512 - Copy.zip`
- Latest included frontend sequence: 221
- Sequence 222 journal foundation is included in this package.

### What this patch adds
- Separate explicit **Post to Ledger** action for approved invoices; approval remains separate.
- Server-side posting authorization action `post_invoice`.
- Readiness gate checks approved company COA, VAT recovery policy and posting policy; approved line-level GL codes; reconciled invoice header/line amounts; approved VAT treatment by rate; payment evidence; and approved settlement-account mapping. Credit-card settlement requires a separately approved bank + card-network mapping (for example ENBD + VISA and ENBD + Mastercard resolve to different GL accounts).
- Balanced AP journal creation and finalization in PostgreSQL, with one journal per invoice and idempotency/duplicate guards.
- GL and Trial Balance views derived only from posted journal headers/lines.
- Posted Input VAT view includes recoverable VAT journal debits only.
- AP-scope financial statement summary from approved COA mappings.
- Separate report workbooks in `Accounting_Reports`:
  - `General_Ledger.xlsx`
  - `Trial_Balance.xlsx`
  - `Input_VAT_Register.xlsx`
  - `AP_Financial_Statement_Summary.xlsx`
- Separate subsidiary Excel workbooks:
  - `Subsidiary_Ledgers/Suppliers_Vendors/<Supplier>/<Supplier>_Subsidiary_Ledger.xlsx`
  - `Subsidiary_Ledgers/Expenses/<Expense Type>/<Expense Type>_Subsidiary_Ledger.xlsx`
  - `Subsidiary_Ledgers/Others/`
- Each subsidiary ledger visibly contains Invoice Number / Reference No., Transaction Date, Date Posted, GL Code, GL Description and Amount (AED). A hidden source posting-line ID prevents duplicate rows on retries.
- A separate additive COA seed script imports all workbook COA rows as **DRAFT and inactive**, without overwriting existing accounts. The workbook is also placed under `database/coa_masterfile/`.

### SQL application order (not executed)
1. Existing V4 core SQL and prior migrations according to the current installer.
2. `database/migrations/222_ap_journal_foundation.sql`
3. `database/migrations/223_ap_posting_and_subledgers.sql`
4. `database/migrations/224_seed_prototype_coa_draft.sql`

Do not execute migrations from this package against the live database until a verified PostgreSQL backup and schema review are completed.

### Critical accounting controls
- Approval does not post.
- Only the explicit Post to Ledger action can initiate posting.
- Journal is created only when all required accounting controls pass.
- Missing/unapproved GL, VAT, company COA, posting policy, payment evidence or settlement mapping blocks posting.
- No VAT recoverability or payment account is inferred.
- Credit-note posting remains blocked pending a separately approved credit-note/reversal policy. Asset/capitalization lines are held until an approved capitalization policy and asset posting workflow are configured.
- Posted invoice/journal protections from Sequence 222 remain in force.
- Subsidiary ledgers are generated only from finalized posted expense journal lines.
- Credit-card GL mappings are bank + network specific; e.g. ENBD Visa and ENBD Mastercard cannot share the same mapping by default. Debit and prepaid card mappings are separately issuer/network-specific and must point to approved asset accounts. Bank/network mapping records must be approved.
- Debit cards map to their linked bank account; they are not credit-card liabilities.
- NOL is a transit stored-value product, not a bank credit-card liability.
- AP-only reports are not represented as complete company financial statements. Full Balance Sheet and Income Statement require complete company GL, opening balances, AR and period-close entries.

### COA status
- Prototype COA entries are seeded as DRAFT/inactive.
- Bank/network combinations are examples only and do not prove issuer/product availability.
- `COMPANY_COA`, `VAT_RECOVERY_POLICY`, `POSTING_POLICY`, VAT treatment mappings and payment settlement mappings remain unapproved/empty until configured by the company.
- Therefore posting is expected to return a clear BLOCKED response until configuration and line-level GL allocations are approved.

### Validation performed
- Python syntax compilation
- Focused pure-function and Excel idempotency tests
- ZIP integrity check
- Static checks that approval route remains distinct from posting route
- No live PostgreSQL migration or database posting test
- No Windows/browser acceptance test

### Preservation
- OCR engine, OCR settings, image preprocessing, TXT-first extraction, supplier recognition and existing invoice upload flow are unchanged.
- Existing invoice register workbook is not replaced; accounting reports and subsidiary ledgers are separate files.
- No `.env` changes, no database reset, no production SQL execution.

Foreign-currency posting requires a verified historical Forex Rate, Rate Date and AED Equivalent; the journal posts in AED and retains source-currency/FX details.
