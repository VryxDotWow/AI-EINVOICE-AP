VRYX E-INVOICING AP V4 — COA MASTERFILE PROTOTYPE
Folder destination:
  <AI-VRYX-EINVOICING-V4>\database\coa_masterfile\

HOW TO INSTALL THE FILES
1. Extract this ZIP into the root of your existing AI-VRYX-EINVOICING-V4 project.
2. The ZIP creates database\coa_masterfile\ and places the Excel and SQL files there.
3. Keep the Excel workbook as the working COA masterfile.
4. Keep the SQL file in this folder for review and controlled testing.

WHICH SQL FILE IS THE PRIMARY SCRIPT?
  001_VRYX_COA_BANK_CARD_PROTOTYPE.sql

This is the consolidated prototype script. It creates the prototype COA/bank/card
tables and inserts the example bank/network, prepaid and NOL COA rows. It is NOT
automatically executed by extracting the ZIP.

REFERENCE SQL FILES
The files under _reference_only are prior/base SQL references. Do not execute them
as a bundle with the primary script. They are retained for traceability and review.

IMPORTANT
- No production database connection or migration has been performed.
- Do not execute the primary SQL against the live V4 database yet.
- The proposed GL codes are DRAFT prototype examples, not approved company codes.
- Bank directory entries do not prove a bank issues a particular card/network.
- The bank/card master tables are schema only; actual bank/card records must be
  verified and entered separately.
- Debit cards should map to their linked bank account, not a credit-card payable.
- NOL is a transit stored-value product, not a bank credit-card network.
- Never store full card number, CVV, PIN, OTP or online banking credentials.
