VRYX GL CODE APPROVAL & MAPPING REPAIR UTILITY
================================================

This is a NEW standalone utility. The project did not previously contain a
Utilities folder; this package creates it.

FILES
-----
GL_Code_Approval_Mapping_Repair.py
    Standalone desktop utility with database connection test, read-only
    diagnostics, mapping preview, and controlled mapping repair.

RUN_GL_CODE_REPAIR_UTILITY.bat
    Windows launcher.

HOW TO USE
----------
1. Extract/copy the new Utilities folder into the root of the existing
   AI-VRYX-EINVOICING-V4 project folder.
2. Confirm the existing project .env file remains in the project root.
   The utility reads DATABASE_URL from that file. It does not create,
   print, or modify credentials.
3. Ensure the project's Python dependencies are installed.
4. Double-click RUN_GL_CODE_REPAIR_UTILITY.bat.
5. Test Database Connection.
6. Run Read-Only Diagnostics first.
7. For a mapping repair, enter the exact category name, GL account code,
   and administrator/approver name. Preview before applying.

SAFETY BOUNDARIES
-----------------
- Does not edit or import the AP app's runtime modules.
- Does not modify the dashboard, frontend, backend, OCR, invoice review,
  VAT, posting, JV/JE, delete/purge, database schema, or sequences.
- Does not create categories or GL accounts.
- Does not approve a GL account. A target GL account must already be active,
  APPROVED, account_type EXPENSE, and company_code 1.
- A mapping repair changes only the selected category's mapping row(s),
  after a confirmation prompt.
- It does not automatically repair every category.
- Uses database transaction handling; errors roll back the transaction.

NOTE
----
The supplied source ZIP has flattened file paths (all 599 entries at ZIP root).
This utility is packaged under a new Utilities/ folder in the output archive.
When copying it into your live project, place the Utilities folder directly
inside C:\Users\Victor Rick\Documents\AI-VRYX-EINVOICING-V4.

DISPLAY THEME
-------------
The utility uses a low-glare black background with gold headings and dark
controls. Restart the utility after replacing the Utilities folder files.

EASIER MAPPING FORM (UPDATED)
-----------------------------
The repair form now uses drop-down lists instead of requiring manual typing.
1. Run Read-Only Diagnostics.
2. Click Load / Refresh Lists.
3. Select an active expense category.
4. Select from eligible GL accounts only (active, APPROVED, EXPENSE, Company 1).
5. The approver field defaults to VRYX Administrator; edit if required.
6. Preview Selected Mapping.
7. Use Confirm & Apply only after reviewing the preview.
The dropdowns reduce spelling and GL-code entry mistakes. The utility still
does not approve GL accounts or create new accounts/categories.

PENDING INVOICE CATEGORY REVIEW (NEW)
-------------------------------------
Use the "Review Pending Invoice Categories" button to load staged invoice
lines in AP_UPLOAD_INTAKE_ITEMS whose parent upload is still PENDING_REVIEW
and whose classification needs review.

The utility displays the source invoice filename, item description, current
category, a conservative product-based suggestion, classification status,
and GL status. Select a line, review the suggested category, and click
"Accept Category Only".

This action:
- Saves expense_category_id and expense_category on the staged invoice line.
- Sets classification_status to USER_CLASSIFIED and records the reviewer.
- Writes an AP_EXPENSE_CLASSIFICATION_AUDIT entry.
- Does NOT assign a GL code, approve a GL mapping, approve the invoice,
  or enable journal posting. GL allocation remains a separate control.

The utility uses the existing AP_UPLOAD_INTAKE_ITEMS and
AP_EXPENSE_CLASSIFICATION_AUDIT tables. It does not modify the AP application
source code or schema. If those tables are absent, it stops without changes.

DROPDOWN / SEARCH IMPROVEMENTS
------------------------------
The category and approved GL account fields now load automatically at startup.
They are editable searchable combo boxes: type any part of a category/account
name or code to filter the list, then select a result. Selecting a category
shows up to five account-name similarity suggestions; these are suggestions
only and do not automatically apply a mapping. The utility still validates
that any selected GL is active, APPROVED, EXPENSE, and Company Code 1.

VISIBLE ACTION BUTTONS / LAYOUT FIX
-----------------------------------
The main utility window is enlarged and the diagnostic table/log are shorter
so the mapping action row is visible without scrolling on a typical desktop.
The mapping controls now show:
1. Preview Mapping
2. Confirm & Apply GL Mapping
3. Review Invoice Lines / Accept Category Only

The third button opens the pending invoice-line review window. Category-only
acceptance must be performed on a selected staged invoice line there; it is
not the same as creating a category-to-GL mapping.

SAFETY FIX FOR PET CATEGORIES
-----------------------------
Selecting Pet Supplies no longer suggests Food Supplies based on the shared
word "Supplies". If no dedicated pet-related approved GL is verified, the
utility tells the operator to leave the GL unassigned and use category-only
acceptance for the invoice line.
