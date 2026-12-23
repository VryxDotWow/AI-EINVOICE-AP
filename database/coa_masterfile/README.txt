VRYX COA MASTERFILE — V4 ACCOUNTING INTEGRATION

This is the approved prototype working workbook location:
database/coa_masterfile/VRYX_STRUCTURED_CHART_OF_ACCOUNTS_MASTERFILE.xlsx

The proposed accounts are DRAFT. Sequence 224 seeds them into AP_GL_ACCOUNT_MASTER
as inactive DRAFT records only. Do not activate or approve any account until checked
against the actual company COA.

SQL order:
1. database/migrations/222_ap_journal_foundation.sql
2. database/migrations/223_ap_posting_and_subledgers.sql
3. database/migrations/224_seed_prototype_coa_draft.sql

Do not run these scripts against production until a verified backup and schema review.
COMPANY_COA, VAT_RECOVERY_POLICY, POSTING_POLICY, VAT treatment and payment
settlement mappings remain STANDBY/unapproved; posting is intentionally blocked.
