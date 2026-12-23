from decimal import Decimal
import pytest

from backend.ap_journal_engine import (
    AccountingConfigurationError,
    money,
    validate_balanced_lines,
)


def test_money_rounds_to_two_decimal_places():
    assert money("10.005") == Decimal("10.01")


def test_balanced_journal_passes():
    debit, credit = validate_balanced_lines([
        {"account_code":"EXP-001","account_name":"Expense","debit":"100.00","credit":"0"},
        {"account_code":"AP-001","account_name":"Accounts Payable","debit":"0","credit":"100.00"},
    ])
    assert debit == credit == Decimal("100.00")


@pytest.mark.parametrize("lines", [
    [],
    [{"account_code":"A","account_name":"A","debit":"10","credit":"0"}],
    [
        {"account_code":"A","account_name":"A","debit":"10","credit":"0"},
        {"account_code":"B","account_name":"B","debit":"0","credit":"9"},
    ],
    [
        {"account_code":"A","account_name":"A","debit":"10","credit":"1"},
        {"account_code":"B","account_name":"B","debit":"0","credit":"9"},
    ],
])
def test_invalid_or_unbalanced_journal_is_rejected(lines):
    with pytest.raises(AccountingConfigurationError):
        validate_balanced_lines(lines)
