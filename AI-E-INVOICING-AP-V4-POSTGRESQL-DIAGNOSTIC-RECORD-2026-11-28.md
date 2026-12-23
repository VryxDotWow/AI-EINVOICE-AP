# AI-E-INVOICING-AP V4 — PostgreSQL Diagnostic Record

**Recorded:** 28 November 2026  
**Environment:** Windows PowerShell / pgAdmin 4 / PostgreSQL 18  
**Project folder:** `C:\Users\Victor Rick\Documents\ai-vryx-einvoicing-v4`  
**Database:** `vryx_einvoice_ap`  
**Database user:** `postgres`  
**Schema inspected:** `public`  
**Diagnostic script:** `clean_sql_records.py`  
**Operation:** Read-only preview — no records were deleted.

## 1. Connection and execution

The PostgreSQL Python driver was installed successfully:

```powershell
pip install "psycopg[binary]>=3.1"
```

The database connection was configured in the current PowerShell session using:

```powershell
$env:DATABASE_URL = "postgresql://postgres:YOUR_PASSWORD@localhost:5432/vryx_einvoice_ap"
```

The password placeholder must be replaced locally with the actual PostgreSQL password. Do not save or publish the real password in project documentation or source control.

The preview was run with:

```powershell
python clean_sql_records.py
```

## 2. Preview result

The script successfully connected and reported:

- Database: `vryx_einvoice_ap`
- User: `postgres`
- Schema: `public`
- Tables found: **13**
- Total rows currently present: **13**

| Table | Rows |
|---|---:|
| `ap_accounting_policy_settings` | 0 |
| `ap_expense_category_master` | 11 |
| `ap_input_vat` | 0 |
| `ap_invoice_audit_log` | 0 |
| `ap_invoice_items` | 0 |
| `ap_invoice_summary` | 0 |
| `ap_invoice_total_amt` | 1 |
| `ap_item_master` | 0 |
| `ap_product_research_log` | 0 |
| `ap_suppliers` | 0 |
| `ap_unidentified_items_review` | 0 |
| `ap_upload_intake_audit_log` | 0 |
| `ap_upload_intake_queue` | 1 |
| **Total** | **13** |

## 3. Interpretation and cautions

The preview shows that, at the time of inspection:

- `ap_expense_category_master` contained 11 rows.
- `ap_invoice_total_amt` contained 1 row.
- `ap_upload_intake_queue` contained 1 row.
- The other 10 listed tables contained 0 rows.
- The invoice summary and invoice item tables were empty in this preview.

This is a point-in-time row-count snapshot only. It does not by itself establish whether the remaining rows are test data, configuration/master data, or records needed by the application. In particular, `ap_expense_category_master` may contain reference/master data required for normal operation and must not be removed without a deliberate decision.

## 4. Cleanup script safety status

The script was run **without** `--execute`. Its output explicitly stated:

`PREVIEW ONLY — nothing was deleted.`

Therefore, this diagnostic run did not delete or modify any PostgreSQL rows.

The script's destructive mode uses `TRUNCATE ... RESTART IDENTITY CASCADE`. That operation can empty dependent tables as well as the listed tables. It must not be run against this database until the user has reviewed the table inventory, confirmed which master/configuration data must be preserved, and taken a verified backup.

## 5. Next database action

Do not execute the all-table cleanup command as the next step. First inspect the single row in `ap_invoice_total_amt`, the single row in `ap_upload_intake_queue`, and the 11 rows in `ap_expense_category_master`. Decide which rows are disposable test/transaction data and which are required reference data. Prefer targeted, relationship-aware cleanup over truncating the entire schema.

**Status:** PostgreSQL connection verified; 13-table read-only preview completed; destructive cleanup not authorized or performed.
