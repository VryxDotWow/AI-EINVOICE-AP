# VRYX-EINVOICE-AP-V4 — LOCKED APPROVAL, VALIDATION, ACCOUNTING COLUMNS & DASHBOARD GRAPHS

**Status:** AUTHORITATIVE LOCKED REQUIREMENTS — specification only; implementation is not yet completed by this document.
**Scope:** Accounts Payable (AP) only. Preserve existing V4 UI, PostgreSQL records, `.env`, original uploaded documents, existing worksheets, and working functions.

## 1. Recent Invoices approval UI

- Keep the existing Recent Invoices screen and its current visual design. Do not create a separate approval page.
- Add one selection checkbox immediately before the Date value/column on each invoice row.
- The **Approve** button is hidden when no invoice is selected.
- As soon as at least one invoice is selected, show **Approve** beside/at the top of the **Recent Invoices** heading.
- Support selecting one invoice or multiple invoices.
- Keep the existing per-invoice Delete action. Deletion is not approval.

## 2. Mandatory AI validation gate

Before approval, and again immediately before any posting operation, validate each selected invoice. At minimum check:

- Required supplier, invoice number, invoice date, and required monetary fields are present.
- A dash (`-`) or blank in a required field is treated as missing, not as a valid value.
- Extracted values and arithmetic are internally consistent (including subtotal + VAT versus gross total, subject to applicable invoice structure).
- Duplicate checks cover existing uploaded/intake records, approved records, and posted transactions where authoritative ledger data is available.
- Already-posted invoices and duplicates are never approved or posted again.
- Incorrect, incomplete, inconsistent, or unverifiable records are blocked and remain pending or in the appropriate exception/review state. Do not guess or silently repair missing accounting values.
- In a mixed batch, eligible invoices may proceed while blocked invoices remain pending/exception. Show per-invoice reasons and counts; never report blocked invoices as approved or posted.

## 3. Duplicate and posted-transaction behavior

- Detect and identify a duplicate/already-posted match, highlight the affected row in red, and show the matching invoice/posted reference when available.
- While the duplicate warning is active, upload controls remain locked as already specified. Pressing **ESC** dismisses the warning and restores upload availability.
- ESC only dismisses the warning. It does not approve, post, delete, or clear the duplicate status.
- The duplicate record remains pending for user action and retains its individual Delete button. Deleting a duplicate must not delete the original posted transaction or shared/original supporting documents.
- If authoritative posted-ledger data cannot be checked, report that posted status is unverified; do not claim the invoice is clear.

## 4. Batch approval and posting safeguards

- Authorization is required for the approval action. The agreed temporary password was `admin123`; implementation must not hardcode plaintext credentials in frontend code or store plaintext in the database. Use a server-side password hash/secure configuration and an appropriate change/rotation process.
- Revalidate selected invoices on the server at action time; do not trust checkbox state or client-side validation.
- Only validated, eligible invoices proceed. Duplicates, already-posted, incomplete, and incorrect records are excluded and remain pending/exception for user action.
- Distinguish **approval** from **ledger posting**. The current project status says automatic GL posting/accounting posting is not performed. Do not set `POSTED = YES` merely because an invoice was approved or saved to the AP register. Set it only after an actual posting integration confirms success.
- After processing, report approved, successfully posted (if actual posting exists), duplicate-skipped, and validation-blocked counts separately. Refresh Recent Invoices and relevant KPIs from PostgreSQL.

## 5. Locked accounting determinant columns

Add the following columns in exactly this order wherever the corresponding invoice/accounting data is represented in the existing PostgreSQL structures and existing XLSX/CSV/TXT outputs:

1. `PENDING`
2. `POSTED`
3. `REPORT`
4. `CASHFLOW`
5. `RETAINED_EARNINGS`

### Column semantics

- `PENDING`: indicates whether the invoice/transaction remains pending review, approval, or posting. Keep lifecycle meaning explicit; do not mark a duplicate as approved.
- `POSTED`: indicates confirmed ledger posting only. Use `YES` only after confirmed successful posting; otherwise `NO`/not posted.
- `REPORT`: reporting classification, such as `BS`, `IS`, or `BOTH`, only when supported by validated accounting treatment.
- `CASHFLOW`: cash-flow treatment such as `OPERATING`, `INVESTING`, `FINANCING`, or `NON_CASH`, only when supported by accounting facts. An unpaid supplier invoice is not automatically a cash outflow.
- `RETAINED_EARNINGS`: retained-earnings impact/classification. Ordinary supplier invoices must not directly post to retained earnings; period-end closing rules govern the transfer of net income/loss.

Do not invent classifications. Where accounting information is insufficient, leave the value unassigned/unknown and flag for review.

### File/database constraints

- PostgreSQL remains the system of record. Apply additive, backward-compatible schema changes; no database reset, destructive migration, or loss of existing invoice data.
- XLSX: add columns to the existing relevant worksheet(s); **do not add a new worksheet**.
- CSV: append/include the five columns in the relevant existing header/export format, preserving existing data.
- TXT: include the five determinants in the existing output format without destroying extracted OCR text.
- SQL: include the corresponding fields in the existing invoice/accounting data model via additive migration.
- Preserve existing source documents and unrelated records.

## 6. Dashboard graphs — live data requirement

Replace static/hardcoded chart values with live PostgreSQL-derived data:

- **VAT Status** chart: calculate actual counts/amounts by supported VAT validation status. Do not display sample percentages as live values.
- **Monthly AP Spend** chart: calculate monthly totals from valid AP invoice data and actual invoice dates/amounts. Define and document whether pending invoices are included; avoid duplicate counting.
- Refresh chart data after upload, approval, deletion, and any confirmed posting/status change.
- Empty datasets must show a clear empty state, not fabricated bars or percentages.
- Chart/API failures must show an error/ unavailable state and must not silently fall back to misleading sample figures.

## 7. Refresh and consistency

After upload, extraction, approval, duplicate detection/dismissal, deletion, or confirmed posting, refresh the affected invoice list, Pending/Approved KPIs, financial KPIs, and graphs from current PostgreSQL data. Keep duplicate and invalid records out of approved/posted totals.

## 8. Preservation / prohibited changes

- Keep the existing dashboard screen and black-and-gold design.
- No new XLSX worksheets.
- Do not reset or replace PostgreSQL.
- Do not overwrite/delete original uploaded PDFs or shared supporting files.
- Do not alter `.env`.
- Do not remove or regress existing per-invoice Delete, PDF viewing, upload, OCR, or export functions.
- Do not claim live ledger posting, live PostgreSQL testing, or working graphs until actually integrated and tested in the user's environment.

## 9. Implementation acceptance checklist

- [ ] Checkbox appears immediately before Date on each invoice row.
- [ ] Approve button appears beside Recent Invoices heading only when selection count is at least one.
- [ ] Single and multiple selection work.
- [ ] Server-side revalidation blocks dashes/missing required fields, wrong/inconsistent records, duplicates, and already-posted records.
- [ ] Batch results identify successful, blocked, and duplicate-skipped records separately.
- [ ] Authorization is securely handled server-side.
- [ ] `PENDING`, `POSTED`, `REPORT`, `CASHFLOW`, `RETAINED_EARNINGS` exist in the intended data structures and in the specified order.
- [ ] XLSX uses existing worksheet(s) only.
- [ ] Graphs show live PostgreSQL data, refresh correctly, and handle empty/error states.
- [ ] Existing Delete, PDF viewer, upload, OCR, and export functions pass regression checks.
- [ ] Migration is additive and preserves existing data; no live DB changes without backup and explicit execution.

---
**Authority:** This document records the user's locked V4 requirements. It is a specification, not evidence that the features have already been implemented. Any change requires the user's explicit authorization.
