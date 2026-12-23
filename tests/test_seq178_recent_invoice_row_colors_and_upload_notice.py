from pathlib import Path

HTML = (Path(__file__).resolve().parents[1] / "frontend" / "index.html").read_text(encoding="utf-8")


def test_approved_and_pending_recent_invoice_rows_have_requested_font_colors():
    assert '#recentInvoicesBody tr[data-invoice-state="approved"] td{color:#fff}' in HTML
    assert '#recentInvoicesBody tr[data-invoice-state="pending"] td{color:#35d36b}' in HTML


def test_successful_batch_upload_does_not_show_redundant_success_toast():
    assert "successfully transferred to Uploaded-Doc" not in HTML
    assert "if(failed)message=failed+" in HTML
    assert "if(message)toast(message);" in HTML


def test_duplicate_and_failure_notifications_are_preserved():
    assert "showRecentDuplicateNotice('DUPLICATE" in HTML
    assert "Batch upload failed:" in HTML
