from __future__ import annotations
import json
from contextlib import contextmanager
from pathlib import Path
from uuid import UUID


def test_nullable_hash_is_serialized_into_typed_jsonb_not_polymorphic_sql_params():
    source = (Path(__file__).parents[1] / "backend" / "ap_intake.py").read_text(encoding="utf-8")
    assert "classification_snapshot = json.dumps({" in source
    assert "upload_audit_snapshot = json.dumps({" in source
    assert "SET intake_snapshot=COALESCE(intake_snapshot,'{}'::jsonb) || %s::jsonb" in source
    assert "SET event_details=COALESCE(event_details,'{}'::jsonb) || %s::jsonb" in source
    assert '"file_sha256": current.get("file_sha256")' in source
    # The legacy NULL hash must no longer be a standalone placeholder passed to jsonb_build_object.
    assert "'file_sha256',%s" not in source


def test_full_pending_delete_path_with_null_file_hash_removes_linked_files_and_excel_row(tmp_path, monkeypatch):
    # The test exercises the deletion transaction with a fake connection; the
    # runtime package has psycopg installed in the user's .venv, not this test host.
    import sys, types
    fake_psycopg = types.ModuleType("psycopg")
    fake_sql = types.SimpleNamespace(SQL=lambda value: value, Identifier=lambda *parts: ".".join(parts))
    fake_psycopg.sql = fake_sql
    fake_rows = types.ModuleType("psycopg.rows")
    fake_rows.dict_row = object()
    monkeypatch.setitem(sys.modules, "psycopg", fake_psycopg)
    monkeypatch.setitem(sys.modules, "psycopg.rows", fake_rows)

    import backend.ap_intake as intake
    import backend.ap_artifacts as artifacts
    import backend.ap_config as config
    import backend.ap_excel_register as excel

    intake_id = UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa")
    upload_root = tmp_path / "Uploaded-Doc"
    data_root = tmp_path / "data"
    text_root = data_root / "Extracted-Text"
    csv_root = data_root / "Extracted-CSV"
    xlsx_root = data_root / "Extracted-XLSX"
    for folder in (upload_root, text_root, csv_root, xlsx_root):
        folder.mkdir(parents=True, exist_ok=True)

    original = upload_root / "invoice-legacy.pdf"
    txt = text_root / f"{intake_id}.txt"
    header = csv_root / f"{intake_id}_header.csv"
    items = csv_root / f"{intake_id}_items.csv"
    xlsx = xlsx_root / f"{intake_id}_lines.xlsx"
    for path in (original, txt, header, items, xlsx):
        path.write_text("linked artifact", encoding="utf-8")

    monkeypatch.setattr(config.settings, "UPLOAD_DIR", upload_root)
    monkeypatch.setattr(config.settings, "DATA_DIR", data_root)
    monkeypatch.setattr(artifacts, "artifact_paths", lambda _uid: {
        "text": txt, "header_csv": header, "items_csv": items
    })

    class Result:
        def __init__(self, row=None, rows=None, rowcount=0):
            self._row = row
            self._rows = rows or []
            self.rowcount = rowcount
        def fetchone(self): return self._row
        def fetchall(self): return self._rows

    class FakeConnection:
        def __init__(self):
            self.sql_calls = []
        def execute(self, query, params=None):
            q = str(query)
            self.sql_calls.append((q, params))
            if "UPDATE public.ap_upload_intake_queue" in q and "batch_id = 'LEGACY-'" in q:
                return Result(rowcount=0)
            if "SELECT intake_id, original_filename, processing_status" in q:
                return Result(row={
                    "intake_id": intake_id,
                    "original_filename": original.name,
                    "processing_status": "PENDING_REVIEW",
                    "file_sha256": None,
                    "local_storage_path": str(original),
                    "batch_id": "LEGACY-aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
                    "batch_uploaded_at": None,
                    "uploaded_at": None,
                    "extraction_method": "OCR",
                    "extraction_result": {},
                })
            if "SELECT child_ns.nspname AS child_schema" in q:
                return Result(rows=[])
            if "DELETE FROM public.AP_UPLOAD_INTAKE_QUEUE" in q:
                return Result(row={"intake_id": intake_id})
            return Result(rowcount=0)

    fake_conn = FakeConnection()
    @contextmanager
    def fake_get_connection():
        yield fake_conn
    monkeypatch.setattr(intake, "get_connection", fake_get_connection)

    excel_calls = []
    monkeypatch.setattr(excel, "remove_invoice", lambda **kwargs: excel_calls.append(kwargs) or 1)
    monkeypatch.setattr(excel, "refresh_views", lambda: None)

    result = intake.clear_intake(str(intake_id), "test delete")

    assert result["processing_status"] == "DELETED"
    assert result["original_file_deleted"] is True
    assert result["txt_deleted"] is True
    assert result["csv_deleted"] is True
    assert not any(p.exists() for p in (original, txt, header, items, xlsx))
    assert excel_calls == [{"intake_id": str(intake_id)}]

    # The audit payload carries null hash inside JSON, while the only SQL values
    # bound in those two audit updates are a non-null JSON string and a UUID.
    audit_calls = [(q, p) for q, p in fake_conn.sql_calls if "AP_CLASSIFICATION_AUDIT" in q or "AP_UPLOAD_INTAKE_AUDIT_LOG" in q]
    assert len(audit_calls) == 2
    for query, params in audit_calls:
        payload = json.loads(params[0])
        assert payload["deleted_intake_snapshot"]["file_sha256"] is None
        assert len(params) == 2
        assert params[0] is not None


def test_delete_retry_finishes_quarantined_files_and_excel_when_intake_row_is_already_gone(tmp_path, monkeypatch):
    import sys, types
    fake_psycopg = types.ModuleType("psycopg")
    fake_psycopg.sql = types.SimpleNamespace(SQL=lambda value: value, Identifier=lambda *parts: ".".join(parts))
    fake_rows = types.ModuleType("psycopg.rows")
    fake_rows.dict_row = object()
    monkeypatch.setitem(sys.modules, "psycopg", fake_psycopg)
    monkeypatch.setitem(sys.modules, "psycopg.rows", fake_rows)

    import backend.ap_intake as intake
    import backend.ap_artifacts as artifacts
    import backend.ap_config as config
    import backend.ap_excel_register as excel

    intake_id = UUID("bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb")
    upload_root = tmp_path / "Uploaded-Doc"
    data_root = tmp_path / "data"
    text_root = data_root / "Extracted-Text"
    csv_root = data_root / "Extracted-CSV"
    xlsx_root = data_root / "Extracted-XLSX"
    for folder in (upload_root, text_root, csv_root, xlsx_root):
        folder.mkdir(parents=True, exist_ok=True)
    tombstones = [
        upload_root / f"invoice.pdf.deletepending-{intake_id}",
        text_root / f"{intake_id}.txt.deletepending-{intake_id}",
        csv_root / f"{intake_id}_header.csv.deletepending-{intake_id}",
        csv_root / f"{intake_id}_items.csv.deletepending-{intake_id}",
        xlsx_root / f"{intake_id}_lines.xlsx.deletepending-{intake_id}",
    ]
    for path in tombstones:
        path.write_text("quarantined", encoding="utf-8")
    direct = {
        "text": text_root / f"{intake_id}.txt",
        "header_csv": csv_root / f"{intake_id}_header.csv",
        "items_csv": csv_root / f"{intake_id}_items.csv",
    }
    for path in direct.values():
        path.write_text("leftover", encoding="utf-8")

    monkeypatch.setattr(config.settings, "UPLOAD_DIR", upload_root)
    monkeypatch.setattr(config.settings, "DATA_DIR", data_root)
    monkeypatch.setattr(artifacts, "artifact_paths", lambda _uid: direct)

    class Result:
        rowcount = 0
        def fetchone(self): return None
        def fetchall(self): return []
    class FakeConnection:
        def execute(self, query, params=None):
            if "SELECT intake_id, original_filename, processing_status" in str(query):
                return Result()
            return Result()
    fake_conn = FakeConnection()
    @contextmanager
    def fake_get_connection():
        yield fake_conn
    monkeypatch.setattr(intake, "get_connection", fake_get_connection)

    excel_calls = []
    monkeypatch.setattr(excel, "remove_invoice", lambda **kwargs: excel_calls.append(kwargs) or 1)
    monkeypatch.setattr(excel, "refresh_views", lambda: None)

    result = intake.clear_intake(str(intake_id), "retry delete")
    assert result["processing_status"] == "DELETED"
    assert result["already_deleted"] is True
    assert all(not path.exists() for path in tombstones)
    assert all(not path.exists() for path in direct.values())
    assert excel_calls == [{"intake_id": str(intake_id)}]


def test_registered_delete_serializes_nullable_classification_snapshot_to_jsonb():
    source = (Path(__file__).parents[1] / "backend" / "ap_invoice_delete.py").read_text(encoding="utf-8")
    assert "classification_snapshot = json.dumps({" in source
    assert "SET intake_snapshot=COALESCE(intake_snapshot,'{}'::jsonb) || %s::jsonb" in source
    assert '"original_filename": invoice.get("original_filename")' in source
    assert "'original_filename',%s" not in source
    assert "intake_audit_snapshot = json.dumps({" in source
    assert "SET event_details=COALESCE(event_details,'{}'::jsonb) || %s::jsonb" in source
    assert "jsonb_build_object('deleted_intake_snapshot',jsonb_build_object('intake_id',%s" not in source
    assert "Deletion stopped safely: the invoice's unique upload ID could not be resolved." in source


def test_start_batch_verifies_the_running_backend_build_before_opening_dashboard():
    root = Path(__file__).parents[1]
    batch = (root / "START_AP.bat").read_text(encoding="utf-8")
    backend = (root / "backend" / "ap_app.py").read_text(encoding="utf-8")
    assert "SEQ166_DELETE_LIBRARY_TYPED_SQL" in batch
    assert "SEQ166_DELETE_LIBRARY_TYPED_SQL" in backend
    assert "/api/system/build" in batch
    assert "backend\\ap_app" in batch


def test_excel_register_removes_only_the_selected_intake_across_register_and_views(tmp_path, monkeypatch):
    from openpyxl import Workbook, load_workbook
    import backend.ap_excel_register as register

    path = tmp_path / "AI_AP_Invoice_Register.xlsx"
    wb = Workbook()
    source = wb.active
    source.title = "Registered Invoices"
    source.append(register.COLUMNS)
    selected = [None] * len(register.COLUMNS)
    selected[0] = "selected-intake"
    selected[4] = "INV-SELECTED"
    other = [None] * len(register.COLUMNS)
    other[0] = "other-intake"
    other[4] = "INV-KEEP"
    other[register.COLUMNS.index("Input VAT")] = 100.00  # Included in the derived Input VAT worksheet.
    other[register.COLUMNS.index("Status")] = "APPROVED / POSTED"
    other[register.COLUMNS.index("Duplicate Status")] = "DUPLICATE"
    source.append(selected)
    source.append(other)
    for sheet_name in ("Summary Per Invoice", "Input VAT", "Duplicate Invoices", "Posted Invoices"):
        sheet = wb.create_sheet(sheet_name)
        sheet.append(register.COLUMNS)
        sheet.append(selected)
        sheet.append(other)
    wb.save(path)
    monkeypatch.setattr(register, "WORKBOOK_PATH", path)

    removed = register.remove_invoice(intake_id="selected-intake")
    register.refresh_views()

    result = load_workbook(path, data_only=True)
    for sheet_name in ("Registered Invoices", "Summary Per Invoice", "Input VAT", "Duplicate Invoices", "Posted Invoices"):
        sheet = result[sheet_name]
        rows = list(sheet.iter_rows(min_row=2, values_only=True))
        assert not any(row[0] == "selected-intake" for row in rows), sheet_name
        assert any(row[0] == "other-intake" for row in rows), sheet_name
    assert removed >= 1
