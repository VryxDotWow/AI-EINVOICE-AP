from __future__ import annotations
from pathlib import Path
import psycopg
from dotenv import load_dotenv
import os

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")
DATABASE_URL = os.getenv("DATABASE_URL", "")
MIGRATIONS = [
    ROOT / "database" / "core" / "001_ap_core_schema.sql",
    ROOT / "database" / "catalog" / "001_product_research_catalog.sql",
    ROOT / "database" / "core" / "002_repair_legacy_upload_batches.sql",
    ROOT / "database" / "core" / "003_ap_invoice_totals_input_vat.sql",
    ROOT / "database" / "core" / "004_user_classification_workflow.sql",
    ROOT / "database" / "core" / "004_ap_invoice_payment_method.sql",
    ROOT / "database" / "core" / "005_ap_contextual_payment_evidence.sql",
    ROOT / "database" / "core" / "005_accounting_classification_workflow.sql",
    ROOT / "database" / "migrations" / "002_v4_accounting_determinants.sql",
    ROOT / "database" / "migrations" / "154_audit_reversal_and_approval_controls.sql",
    ROOT / "database" / "migrations" / "155_foreign_currency_fx_fields.sql",
    ROOT / "database" / "migrations" / "222_ap_journal_foundation.sql",
    ROOT / "database" / "migrations" / "223_ap_posting_and_subledgers.sql",
    ROOT / "database" / "migrations" / "224_seed_prototype_coa_draft.sql",
    ROOT / "database" / "migrations" / "356_ap_expense_classification_library.sql",
    ROOT / "database" / "migrations" / "358_ap_llm_expense_classification_categories.sql",
    ROOT / "database" / "migrations" / "366_general_expense_gl_mapping.sql",
    ROOT / "database" / "migrations" / "367_approve_general_expense_gl_mapping.sql",
    ROOT / "database" / "migrations" / "369_activate_all_prototype_gl_codes.sql",
    ROOT / "database" / "migrations" / "370_invoice_company_code_posting.sql",
]

def main() -> int:
    if not DATABASE_URL:
        print("ERROR: DATABASE_URL is missing. Copy .env.example to .env and set the local PostgreSQL connection.")
        return 2
    try:
        with psycopg.connect(DATABASE_URL) as conn:
            for migration in MIGRATIONS:
                sql = migration.read_text(encoding="utf-8")
                with conn.transaction():
                    conn.execute(sql)
                print(f"APPLIED: {migration.relative_to(ROOT)}")
        print("PostgreSQL AP core and separate product catalog schemas are ready.")
        return 0
    except Exception as exc:
        print(f"DATABASE INITIALIZATION FAILED: {type(exc).__name__}: {exc}")
        return 1

if __name__ == "__main__":
    raise SystemExit(main())
