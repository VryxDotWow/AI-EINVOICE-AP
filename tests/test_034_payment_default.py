from backend.ap_document_processor import _extract_payment_evidence


def test_missing_payment_method_remains_unclassified_and_requires_review():
    result = _extract_payment_evidence("PINoy Corner Restaurant\nTax Invoice\nGOTO KING\nTotal 15.00\nVAT 0.71")
    assert result["payment_method_text_candidate"] is None
    assert result["payment_category_candidate"] == "UNKNOWN"
    assert result["payment_status_candidate"] == "NOT_VERIFIED"
    assert result["payment_review_required"] is True


def test_explicit_credit_and_debit_rules_are_preserved():
    credit = _extract_payment_evidence("VISA CREDIT 15.00")
    debit = _extract_payment_evidence("VISA DEBIT 15.00")
    assert credit["payment_category_candidate"] == "Credit Card"
    assert debit["payment_category_candidate"] == "Cash in Bank"


def test_explicit_cash_tender_and_change_remains_paid_indicated():
    result = _extract_payment_evidence("Bill Amount 15.00 CASH 20.00 Amount to return 5.00")
    assert result["payment_category_candidate"] == "Cash"
    assert result["payment_status_candidate"] == "PAID_INDICATED"
