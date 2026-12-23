from backend.ap_document_processor import build_extraction_result
from backend.ap_accounting_exports import validate_extracted_accounting


def test_missing_payment_method_remains_unknown_without_claiming_paid():
    result = build_extraction_result(
        "PINoy Corner Restaurant\nReceipt No: RC-1001\nDate: 13/11/2026\n"
        "Net 14.29\nVAT 0.71\nTotal 15.00", "TXT"
    )
    fields = result["fields"]
    assert fields["payment_method_text_candidate"] is None
    assert fields["payment_category_candidate"] == "UNKNOWN"
    assert fields["payment_status_candidate"] == "NOT_VERIFIED"
    assert fields["payment_review_required"] is True


class _NoDuplicateConnection:
    def execute(self, query, params):
        assert "AP_INVOICE_SUMMARY" in query
        return _NoDuplicateCursor()


class _NoDuplicateCursor:
    def fetchone(self):
        return None


def test_balanced_complete_extraction_passes_accounting_gate():
    result = {"fields": {
        "supplier_name_candidate": "Example Supplier",
        "invoice_number_candidate": "INV-1001",
        "invoice_date_candidate": "13/11/2026",
        "net_amount_candidate": 14.29,
        "vat_amount_candidate": 0.71,
        "total_amount_candidate": 15.00,
    }}
    assert validate_extracted_accounting(_NoDuplicateConnection(), "intake", result) == []


def test_unbalanced_extraction_is_blocked():
    result = {"fields": {
        "supplier_name_candidate": "Example Supplier",
        "invoice_number_candidate": "INV-1001",
        "invoice_date_candidate": "13/11/2026",
        "net_amount_candidate": 14.29,
        "vat_amount_candidate": 0.71,
        "total_amount_candidate": 16.00,
    }}
    issues = validate_extracted_accounting(_NoDuplicateConnection(), "intake", result)
    assert any("do not balance" in issue for issue in issues)
