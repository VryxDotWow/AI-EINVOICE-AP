from pathlib import Path

from backend.ap_document_processor import build_extraction_result

ROOT = Path(__file__).resolve().parents[1]


def _fields(pdf_name):
    txt = Path(__file__).parent / "fixtures" / pdf_name
    text = txt.read_text(encoding="utf-8")
    return build_extraction_result(text, "SAVED_TXT_TEST")["fields"]


def test_seq281_invoice_1006_two_column_supplier_and_explicit_total():
    fields = _fields("seq281_invoice_1006.txt")
    assert fields["supplier_name_candidate"] == "ABC COMPANY"
    assert fields["supplier_trn_candidate"] == "323432455"
    assert fields["invoice_number_candidate"] == "1006"
    assert fields["invoice_date_candidate"] == "1-Jul-2026"
    assert fields["currency_candidate"] == "AED"
    assert fields["net_amount_candidate"] == 6000.0
    assert fields["vat_amount_candidate"] == 300.0
    assert fields["vat_rate_percent_candidate"] == 5.0
    assert fields["total_amount_candidate"] == 6300.0


def test_seq281_invoice_1007_total_and_amounts():
    fields = _fields("seq281_invoice_1007.txt")
    assert fields["invoice_number_candidate"] == "1007"
    assert fields["currency_candidate"] == "AED"
    assert fields["net_amount_candidate"] == 59000.0
    assert fields["vat_amount_candidate"] == 2950.0
    assert fields["total_amount_candidate"] == 61950.0


def test_seq281_approval_recovery_replaces_logo_and_zero_placeholders(monkeypatch):
    from contextlib import contextmanager
    import sys, types
    # This unit test replaces the DB connection; provide import-only psycopg stubs.
    psycopg_stub = types.ModuleType("psycopg")
    psycopg_stub.Connection = object
    psycopg_stub.connect = lambda *args, **kwargs: None
    rows_stub = types.ModuleType("psycopg.rows")
    rows_stub.dict_row = object()
    psycopg_stub.rows = rows_stub
    monkeypatch.setitem(sys.modules, "psycopg", psycopg_stub)
    monkeypatch.setitem(sys.modules, "psycopg.rows", rows_stub)
    import backend.ap_review as review

    saved_txt = (Path(__file__).parent / "fixtures" / "seq281_invoice_1006.txt").read_text(encoding="utf-8")
    stored = {
        "intake_id": "00000000-0000-0000-0000-000000000001",
        "original_filename": "1006.pdf",
        "batch_id": "BATCH-TEST",
        "processing_status": "PENDING_REVIEW",
        "extracted_text": saved_txt,
        "extraction_method": "PDF_TEXT",
        "extraction_result": {"fields": {
            "supplier_name_candidate": "INV24.AE",
            "net_amount_candidate": 0.0,
            "vat_amount_candidate": 0.0,
            "total_amount_candidate": 0.0,
        }},
    }
    class FakeConn:
        def __enter__(self): return self
        def __exit__(self, *args): return False
        def execute(self, sql, params):
            if "SELECT intake_id, original_filename" in sql:
                return FakeCursor(stored)
            return FakeCursor({"intake_id": stored["intake_id"]})
    class FakeCursor:
        def __init__(self, row): self.row = row
        def fetchone(self): return self.row
    @contextmanager
    def fake_connection():
        yield FakeConn()

    persisted = []
    monkeypatch.setattr(review, "get_connection", fake_connection)
    monkeypatch.setattr(review, "persist_extracted_accounting", lambda *args: persisted.append(args))
    values = review._recover_approval_fields_from_saved_txt(
        stored["intake_id"],
        {"supplier_name": "INV24.AE", "net_amount": "0.00", "vat_amount": "0.00", "total_amount": "0.00"},
    )
    assert values["supplier_name"] == "ABC COMPANY"
    assert values["net_amount"] == 6000.0
    assert values["vat_amount"] == 300.0
    assert values["total_amount"] == 6300.0
    assert len(persisted) == 1
