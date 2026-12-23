from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]


def test_pending_delete_uuid_parameters_are_explicitly_typed():
    source = (ROOT / "backend" / "ap_intake.py").read_text(encoding="utf-8")
    delete_body = source[source.index("def clear_intake("):]
    assert "WHERE intake_id=%s::uuid" in delete_body
    assert "WHERE file_sha256=%s::text" in delete_body
    assert "intake_id=NULL WHERE intake_id=%s::uuid" in delete_body
    assert "WHERE intake_id=%s RETURNING" not in delete_body
    assert "def _delete_sql(" in source
    assert '"delete_intake_queue_row"' in delete_body


def test_reversed_invoice_cleanup_has_no_untyped_uuid_placeholders():
    source = (ROOT / "backend" / "ap_invoice_delete.py").read_text(encoding="utf-8")
    assert "invoice_id=%s::uuid" in source
    assert "invoice_id<>%s::uuid" in source
    assert "invoice_id=%s\"" not in source
    assert "invoice_id=%s,\"" not in source
    assert "def _delete_sql(" in source
    assert '"detach_reversed_invoice_case"' in source
    assert '"delete_reversed_invoice_summary"' in source


def test_local_delete_library_keeps_existing_in_app_handler_without_external_api():
    source = (ROOT / "backend" / "ap_delete_app.py").read_text(encoding="utf-8")
    assert "def register_delete_app(app)" in source
    assert "delete_selected_upload(intake_id, reason)" in source
    assert "delete_selected_invoice(invoice_id)" in source
    assert "no external API provider or service is used" in source
    assert "VryxAPDeleteApp.createButton" in source


def test_delete_sql_diagnostic_does_not_log_bound_parameter_values():
    for name in ("ap_intake.py", "ap_invoice_delete.py"):
        source = (ROOT / "backend" / name).read_text(encoding="utf-8")
        assert "stage=%s sqlstate=%s query=%s" in source
        assert "Parameter values are deliberately not logged" in source or "Parameter values are never logged" in source


def test_delete_sql_helper_identifies_failure_stage_without_logging_values():
    from backend.ap_intake import _delete_sql

    class FakeConnection:
        def execute(self, query, params=None):
            raise RuntimeError("could not determine data type of parameter $1")

    try:
        _delete_sql(FakeConnection(), "regression_stage", "SELECT %s::uuid", ("not-logged",))
    except RuntimeError as exc:
        message = str(exc)
        assert "regression_stage" in message
        assert "could not determine data type" in message
        assert "not-logged" not in message
    else:
        raise AssertionError("The injected database failure should have been wrapped.")
