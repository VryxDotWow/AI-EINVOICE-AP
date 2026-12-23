VRYX E-INVOICING AP V4 — MISSING SUBTOTAL DERIVATION FIX
PATCH SEQUENCE: 01

ROOT CAUSE
The existing V4 dashboard marked otherwise reconcilable invoices as Financial Review whenever AP_INVOICE_SUMMARY.subtotal was NULL, even when invoice total and VAT were both present and could unambiguously determine subtotal.

FIX
- Recent invoice query derives an effective subtotal as total_amount - vat_amount ONLY when subtotal is missing and total >= VAT >= 0.
- A stored subtotal is never overwritten or replaced. If a stored subtotal conflicts with VAT and total, the row remains invalid.
- VAT greater than total (e.g. Lulu: total 9.75, VAT 57.00) remains Financial Review and is excluded from totals.
- Current Month summary uses the same derived-subtotal rule, while retaining its CURRENT_DATE month boundary.
- The derived subtotal is returned to the existing frontend as the subtotal field so its existing reconciliation check can correctly clear valid rows.
- No frontend or dashboard layout changes.

EXPECTED RESULT FOR THE SCREENSHOT ROWS
- Majid Al Futtaim: total 48.90, VAT 2.33 -> derived subtotal 46.57; mathematically reconciles.
- NEW WEST ZONE: total 17.75, VAT 0.85 -> derived subtotal 16.90; mathematically reconciles.
- Lulu: total 9.75, VAT 57.00 -> cannot derive a non-negative subtotal; remains Financial Review.

IMPORTANT CURRENT MONTH NOTE
The screenshot's three invoice dates are 04 Dec 2024, 14 Nov 2026, and 11 Nov 2026. The dashboard is showing December 2026. Therefore the December 2026 Financial Summary correctly remains zero for these three rows. This patch does not move older invoices into December or change the Current Month filter.

INSTALL
1. Back up the current VRYX AP V4 folder.
2. Replace ONLY backend/ap_repositories.py with the file in this ZIP.
3. Restart the backend.
4. Hard-refresh the dashboard with Ctrl+F5.

PRESERVATION
No .env changes, database reset, schema migration, invoice record rewrite, file deletion, OCR setting change, or UI redesign.

VERIFICATION
- Python syntax compilation: passed.
- Static SQL contract checks: passed.
- Four arithmetic cases: passed.
- ZIP integrity: checked.
- Live PostgreSQL/browser verification: not performed.
