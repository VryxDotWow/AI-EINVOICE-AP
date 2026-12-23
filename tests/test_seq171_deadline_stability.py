from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]


def test_approval_insert_placeholder_count_matches_tuple_values():
    source = (ROOT / 'backend' / 'ap_review.py').read_text(encoding='utf-8')
    match = re.search(r'INSERT INTO public\.AP_INVOICE_SUMMARY.*?VALUES\s*(.*?)\s*RETURNING', source, re.S)
    assert match
    assert match.group(1).count('%s') == 29
    # 13 initial invoice fields + actor + 15 payment/currency fields.
    assert 13 + 1 + 15 == match.group(1).count('%s')


def test_startup_verifies_sequence_172_not_legacy_sequence():
    batch = (ROOT / 'START_AP.bat').read_text(encoding='utf-8')
    app = (ROOT / 'backend' / 'ap_app.py').read_text(encoding='utf-8')
    assert 'SEQ172_CHART_DATE_PARAM_FIX' in batch
    assert 'SEQ172_CHART_DATE_PARAM_FIX' in app
    assert 'SEQ166_DELETE_LIBRARY_TYPED_SQL' not in batch


def test_build_endpoint_fingerprints_live_approval_and_frontend_files():
    app = (ROOT / 'backend' / 'ap_app.py').read_text(encoding='utf-8')
    verifier = (ROOT / 'scripts' / 'verify_ap_backend.ps1').read_text(encoding='utf-8')
    assert 'approval_source_sha256' in app and 'frontend_sha256' in app
    assert 'approval_source_sha256' in verifier and 'frontend_sha256' in verifier


def test_charts_default_to_all_time_for_existing_older_invoices():
    html = (ROOT / 'frontend' / 'index.html').read_text(encoding='utf-8')
    repo = (ROOT / 'backend' / 'ap_repositories.py').read_text(encoding='utf-8')
    assert '<option value="all" selected>All Time</option>' in html
    assert "?.value||'all'" in html
    assert 'period: str = "all"' in repo
    assert 'period if period in allowed else "all"' in repo


def test_password_prompt_uses_non_login_autocomplete():
    html = (ROOT / 'frontend' / 'index.html').read_text(encoding='utf-8')
    assert 'autocomplete="new-password"' in html
    assert 'data-lpignore="true"' in html
    assert 'readonly onfocus="this.removeAttribute(\'readonly\')"' in html
