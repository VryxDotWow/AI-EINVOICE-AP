from datetime import date
from decimal import Decimal
from pathlib import Path

from backend.ap_accounting_evidence import validate_payment_aging_payload


def test_payment_method_is_validated_and_normalized():
    result = validate_payment_aging_payload({"payment_category": "Debit Card"})
    assert result["payment_category"] == "Debit Card"
    assert result["due_date"] is None


def test_due_date_and_outstanding_must_be_supplied_together():
    try:
        validate_payment_aging_payload({"due_date": "2026-12-01"})
    except ValueError as exc:
        assert "together" in str(exc)
    else:
        raise AssertionError("Expected paired due-date/balance validation")


def test_due_date_and_balance_are_parsed_as_verified_values():
    result = validate_payment_aging_payload({
        "due_date": "2026-12-01",
        "outstanding_amount": "125.50",
        "evidence_note": "Supplier statement reference",
    })
    assert result["due_date"] == date(2026, 12, 1)
    assert result["outstanding_amount"] == Decimal("125.50")


def test_negative_outstanding_is_rejected():
    try:
        validate_payment_aging_payload({"due_date": "2026-12-01", "outstanding_amount": "-1"})
    except ValueError as exc:
        assert "negative" in str(exc)
    else:
        raise AssertionError("Expected negative balance validation")


def test_unknown_payment_method_is_rejected():
    try:
        validate_payment_aging_payload({"payment_category": "Maybe Bank Transfer"})
    except ValueError as exc:
        assert "valid verified payment method" in str(exc)
    else:
        raise AssertionError("Expected method validation")


def test_graph_uses_existing_invoice_summary_payment_fields_not_missing_table():
    source = Path("backend/ap_repositories.py").read_text(encoding="utf-8")
    assert "JOIN public.AP_INVOICE_PAYMENT_CLASSIFICATION" not in source
    assert "s.payment_category" in source
    assert "payment_status" in source


def test_migration_creates_supplier_aging_table_and_is_additive():
    migration = Path("database/migrations/288_accounting_evidence_workflow.sql").read_text(encoding="utf-8")
    assert "CREATE TABLE IF NOT EXISTS public.AP_SUPPLIER_AGING_DETAILS" in migration
    assert "ON DELETE RESTRICT" in migration
    assert "DROP TABLE" not in migration.upper()
    assert "TRUNCATE" not in migration.upper()


def test_existing_frontend_endpoints_are_now_implemented():
    source = Path("backend/ap_app.py").read_text(encoding="utf-8")
    assert '@app.get("/api/accounting/invoices-for-classification")' in source
    assert '@app.put("/api/accounting/invoices/<invoice_id>/payment-aging")' in source
