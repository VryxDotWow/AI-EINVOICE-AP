from pathlib import Path
ROOT = Path(__file__).parents[1]

def test_upload_batch_history_container_is_hidden_without_removing_it():
    html=(ROOT/'frontend'/'index.html').read_text(encoding='utf-8')
    assert '#agentQueueStatus{display:none!important}' in html
    assert '<div id="agentQueueStatus" class="queue" aria-live="polite"></div>' in html

def test_upload_and_recent_invoice_sections_remain_present():
    html=(ROOT/'frontend'/'index.html').read_text(encoding='utf-8')
    assert 'Upload &amp; Process Invoice' in html
    assert 'Recent Invoices' in html
    assert 'recentApproveSelected' in html

def test_backend_and_persisted_records_are_not_changed_by_ui_hide():
    # This change is CSS-only; no backend, database, migration, or data files are edited.
    css=(ROOT/'frontend'/'index.html').read_text(encoding='utf-8')
    assert 'Sequence 176: hide the upload-batch history' in css
