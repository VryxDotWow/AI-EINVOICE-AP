# AP Receipt Expense Classification Library

## Purpose
Classify individual receipt item descriptions from the saved TXT file and persist the results in PostgreSQL before invoice approval.

## Expense categories
- Food Supplies
- Janitorial Supplies
- Kitchen Supplies
- Office Supplies
- General Expense (unmatched/ambiguous; requires review)

## Processing sequence
1. Existing worker converts the uploaded PDF/image to the preserved TXT artifact.
2. Existing TXT parser extracts receipt fields and item rows.
3. The additive classification module reads those TXT-derived item descriptions. If the existing parser returns no lines for a compact supermarket receipt, a TXT-only fallback reads description / quantity / amount rows without changing the OCR engine.
4. Approved exact-item learning records are checked first, followed by deterministic keyword rules.
5. Each classified item is written to `public.AP_UPLOAD_INTAKE_ITEMS` and audited in `public.AP_EXPENSE_CLASSIFICATION_AUDIT` immediately after TXT parsing.
6. At invoice approval, the category is transferred from SQL staging to `public.AP_INVOICE_ITEMS`, including the readable `expense_category` column and existing `expense_category_id` foreign key.
7. A single printed VAT rate is allocated to lines only when the receipt's item gross total, taxable amount, VAT amount and summary gross reconcile; otherwise line VAT remains for review.

## PostgreSQL objects
- `AP_EXPENSE_CLASSIFICATION_RULES`
- `AP_EXPENSE_CLASSIFICATION_LEARNING`
- `AP_EXPENSE_CATEGORY_GL_MAP`
- `AP_UPLOAD_INTAKE_ITEMS`
- `AP_EXPENSE_CLASSIFICATION_AUDIT`
- Existing `AP_EXPENSE_CATEGORY_MASTER`
- Existing `AP_INVOICE_ITEMS` (adds `expense_category`)

## Posting controls
Classification is not the same as GL approval. A category is only given an approved GL code when an active, approved mapping exists in `AP_EXPENSE_CATEGORY_GL_MAP` and the linked GL account is active, approved, and of type EXPENSE. No GL codes are invented or seeded.

The existing POST TO JV engine remains unchanged. It continues to enforce the existing GL, VAT, payment, approval, and journal-balance requirements.

## Installation
Apply `database/migrations/356_ap_expense_classification_library.sql` to the existing V4 PostgreSQL database after confirming the verified backup and prerequisite accounting migrations are present. The migration is additive and must be applied before using the new upload classification path.

No live database migration was executed while preparing this patch.
