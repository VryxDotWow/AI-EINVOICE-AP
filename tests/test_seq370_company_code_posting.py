from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_seq370_company_code_migration_is_idempotent_and_registered():
    migration = ROOT / "database" / "migrations" / "370_invoice_company_code_posting.sql"
    sql = migration.read_text(encoding="utf-8").upper()
    initializer = (ROOT / "scripts" / "ap_init_database.py").read_text(encoding="utf-8")

    assert "ADD COLUMN IF NOT EXISTS COMPANY_CODE INTEGER" in sql
    assert "ALTER COLUMN COMPANY_CODE SET DEFAULT 1" in sql
    assert "ALTER COLUMN COMPANY_CODE SET NOT NULL" in sql
    assert "CREATE TABLE IF NOT EXISTS PUBLIC.AP_ACTIVE_COMPANY" in sql
    assert "INSERT INTO PUBLIC.AP_ACTIVE_COMPANY" in sql
    assert '"370_invoice_company_code_posting.sql"' in initializer


def test_journal_posting_company_columns_are_migrated_for_both_tables():
    sql = (ROOT / "database" / "migrations" / "370_invoice_company_code_posting.sql").read_text(encoding="utf-8").upper()
    assert "ALTER TABLE PUBLIC.AP_INVOICE_SUMMARY" in sql
    assert "ALTER TABLE PUBLIC.AP_JOURNAL_HEADERS" in sql
