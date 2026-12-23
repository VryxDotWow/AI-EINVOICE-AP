from pathlib import Path

ROOT = Path(__file__).parents[1]


def test_delete_button_and_api_are_owned_by_ap_delete_app_library():
    module = (ROOT / "backend" / "ap_delete_app.py").read_text(encoding="utf-8")
    app = (ROOT / "backend" / "ap_app.py").read_text(encoding="utf-8")
    html = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
    assert "def register_delete_app(app)" in module
    assert "function createButton(item, options)" in module
    assert "@bp.post(\"/api/invoices/<invoice_id>/delete\")" in module
    assert "@bp.post(\"/api/uploads/<intake_id>/clear\")" in module
    assert "delete_selected_invoice" in module and "delete_selected_upload" in module
    assert "register_delete_app(app)" in app
    assert "<script src=\"/api/delete-app.js\"></script>" in html
    assert "window.VryxAPDeleteApp.createButton(item" in html
    assert "async function deleteRecentInvoiceRecord" not in html


def test_delete_endpoints_are_not_duplicated_in_main_app():
    app = (ROOT / "backend" / "ap_app.py").read_text(encoding="utf-8")
    assert '@app.post("/api/invoices/<invoice_id>/delete")' not in app
    assert '@app.post("/api/uploads/<intake_id>/clear")' not in app
    assert "from backend.ap_invoice_delete import delete_invoice_record" not in app
    assert "clear_intake" not in app


def test_delete_library_serves_component_without_browser_inline_duplication():
    module = (ROOT / "backend" / "ap_delete_app.py").read_text(encoding="utf-8")
    assert '@bp.get("/api/delete-app.js")' in module
    assert 'mimetype="application/javascript; charset=utf-8"' in module
    assert 'response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"' in module
    assert "global.VryxAPDeleteApp = Object.freeze" in module


def test_excel_delete_handles_versioned_registered_invoice_sheet(tmp_path, monkeypatch):
    from openpyxl import Workbook, load_workbook
    import backend.ap_excel_register as register

    path = tmp_path / "AI_AP_Invoice_Register.xlsx"
    wb = Workbook()
    source = wb.active
    source.title = "Registered Invoices V157"
    source.append(register.COLUMNS)
    selected = [None] * len(register.COLUMNS)
    selected[0] = "intake-selected"
    selected[1] = "invoice-selected"
    other = [None] * len(register.COLUMNS)
    other[0] = "intake-keep"
    other[1] = "invoice-keep"
    other[16] = 10.00  # Input VAT view should retain this unrelated invoice.
    other[18] = "APPROVED / POSTED"
    other[28] = "DUPLICATE"
    source.append(selected)
    source.append(other)
    for sheet_name in ("Summary Per Invoice", "Input VAT", "Duplicate Invoices", "Posted Invoices"):
        sheet = wb.create_sheet(sheet_name)
        sheet.append(register.COLUMNS)
        sheet.append(selected)
        sheet.append(other)
    wb.save(path)
    monkeypatch.setattr(register, "WORKBOOK_PATH", path)

    removed = register.remove_invoice(intake_id="intake-selected")
    register.refresh_views()
    saved = load_workbook(path, data_only=True)
    for sheet_name in ("Registered Invoices V157", "Summary Per Invoice", "Input VAT", "Duplicate Invoices", "Posted Invoices"):
        rows = list(saved[sheet_name].iter_rows(min_row=2, values_only=True))
        assert not any(row[0] == "intake-selected" for row in rows), sheet_name
        assert any(row[0] == "intake-keep" for row in rows), sheet_name
    assert removed >= 1
