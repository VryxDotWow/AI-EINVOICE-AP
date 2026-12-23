from datetime import date
from decimal import Decimal

from openpyxl import load_workbook

from backend.ap_posting_engine import money, AccountingPostingError
from backend.ap_subsidiary_ledgers import _safe_folder, _write_line, VISIBLE_HEADERS


def test_money_rounding_and_invalid_values():
    assert money("10.005") == Decimal("10.01")
    try:
        money("not-money")
    except AccountingPostingError:
        pass
    else:
        raise AssertionError("Invalid amount should be blocked")


def test_safe_folder_blocks_path_traversal():
    value = _safe_folder("../../Vendor/../../")
    assert "/" not in value and "\\" not in value and value


def test_subsidiary_workbook_has_required_columns_and_deduplicates(tmp_path, monkeypatch):
    import backend.ap_subsidiary_ledgers as mod
    monkeypatch.setattr(mod, "ROOT", tmp_path)
    path = tmp_path / "Suppliers_Vendors" / "Example Vendor" / "Example Vendor_Subsidiary_Ledger.xlsx"
    row = {
        "journal_line_id":"line-1",
        "invoice_number":"INV-001",
        "transaction_date":date(2026,12,1),
        "date_posted":date(2026,12,2),
        "gl_code":"6000-001",
        "gl_description":"Office Supplies",
        "amount_aed":Decimal("100.00"),
    }
    assert _write_line(path,row) is True
    assert _write_line(path,row) is False
    wb=load_workbook(path,data_only=True)
    ws=wb.active
    assert [ws.cell(1,i).value for i in range(1,7)] == VISIBLE_HEADERS
    assert ws.max_row == 2
    assert ws.cell(2,1).value == "INV-001"
    assert ws.cell(2,6).value == 100.0
    assert ws.column_dimensions["G"].hidden is True
