from pathlib import Path
from openpyxl import Workbook, load_workbook
import importlib.util

ROOT = Path(__file__).resolve().parents[1]

def test_register_clear_preserves_unrelated_sheets_and_headers(tmp_path, monkeypatch):
    import sys, types
    fake_backend = types.ModuleType("backend")
    fake_config = types.ModuleType("backend.ap_config")
    fake_config.settings = types.SimpleNamespace(DATA_DIR=tmp_path / "data", UPLOAD_DIR=tmp_path / "uploads")
    monkeypatch.setitem(sys.modules, "backend", fake_backend)
    monkeypatch.setitem(sys.modules, "backend.ap_config", fake_config)
    module_path = ROOT / "backend" / "ap_excel_register.py"
    spec = importlib.util.spec_from_file_location("seq241_register", module_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    book = Workbook()
    ws = book.active
    ws.title = module.SHEET_NAME
    ws.append(module.COLUMNS)
    ws.append(["intake-1", "invoice-1"])
    summary = book.create_sheet("Summary Per Invoice")
    summary.append(module.COLUMNS)
    summary.append(["intake-1", "invoice-1"])
    protected = book.create_sheet("Sheet1")
    protected.append(["protected", "keep"])
    protected.append(["row", "keep"])
    target = tmp_path / "register.xlsx"
    book.save(target)
    monkeypatch.setattr(module, "WORKBOOK_PATH", target)

    cleared = module.clear_operational_register_rows()
    assert cleared == 1
    wb = load_workbook(target)
    assert wb[module.SHEET_NAME].max_row == 1
    assert all(cell.value is None for row in wb["Summary Per Invoice"].iter_rows() for cell in row)
    assert wb["Sheet1"].max_row == 2
    assert wb[module.SHEET_NAME].cell(1, 1).value == module.COLUMNS[0]

def test_purge_route_runs_clear_sync_refresh_after_file_deletion():
    source = (ROOT / "backend" / "ap_invoice_purge.py").read_text(encoding="utf-8")
    route = source[source.index("def invoice_purge_execute"):]
    clear_at = route.index("clear_operational_register_rows()")
    sync_at = route.index("sync_from_database()")
    refresh_at = route.index("refresh_views()")
    final_count_at = route.index("final_database_rows = sum")
    assert clear_at < sync_at < refresh_at < final_count_at
    assert "register_refresh_completed" in route

def test_frontend_reports_post_purge_register_maintenance():
    source = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
    assert "Register synchronization:" in source
    assert "Derived register refresh:" in source
    assert "Database rows remaining:" in source
