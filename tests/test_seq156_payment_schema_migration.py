from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

def test_startup_initializer_applies_payment_method_and_evidence_migrations():
    initializer = (ROOT / "scripts" / "ap_init_database.py").read_text(encoding="utf-8")
    method = ROOT / "database" / "core" / "004_ap_invoice_payment_method.sql"
    evidence = ROOT / "database" / "core" / "005_ap_contextual_payment_evidence.sql"
    assert method.is_file() and evidence.is_file()
    assert '"004_ap_invoice_payment_method.sql"' in initializer
    assert '"005_ap_contextual_payment_evidence.sql"' in initializer
    assert initializer.index('"004_ap_invoice_payment_method.sql"') < initializer.index('"005_ap_contextual_payment_evidence.sql"')

def test_payment_evidence_migration_is_additive_and_idempotent():
    sql = (ROOT / "database" / "core" / "005_ap_contextual_payment_evidence.sql").read_text(encoding="utf-8").lower()
    for column in ("payment_method_text", "payment_category", "payment_status", "cash_tendered", "change_returned", "payment_evidence_text", "payment_reasoning", "payment_review_required"):
        assert f"add column if not exists {column}" in sql
