from backend.ap_document_processor import _detect_invoice_currency


def test_currency_prefers_total_line_when_other_currency_is_mentioned():
    txt = 'Supplier address: Dubai UAE\nPrices may be quoted in USD\nGrand Total AED 1,050.00'
    assert _detect_invoice_currency(txt) == 'AED'


def test_currency_detects_foreign_currency_on_total_line():
    txt = 'Supplier VAT registration details\nGrand Total USD 250.00'
    assert _detect_invoice_currency(txt) == 'USD'


def test_currency_label_resolves_multiple_mentions():
    txt = 'Supplier address: UAE\nInvoice Currency: EUR\nTotal Amount 100.00'
    assert _detect_invoice_currency(txt) == 'EUR'


def test_currency_does_not_guess_when_multiple_unlabelled_currencies_exist():
    txt = 'Supplier address AED\nPayment accepted USD\nTotal Amount 100.00'
    assert _detect_invoice_currency(txt) is None


def test_delete_fallback_uses_exact_file_identity_not_supplier_or_invoice_number():
    from pathlib import Path
    source = Path(__file__).parents[1] / 'backend' / 'ap_invoice_delete.py'
    code = source.read_text(encoding='utf-8')
    assert 'WHERE file_sha256=%s::text AND original_filename=%s::text' in code
    assert 'multiple intake records match this exact file' in code


def test_pending_recent_invoice_maps_currency_from_saved_txt_extraction_fields():
    from pathlib import Path
    html = (Path(__file__).parents[1] / 'frontend' / 'index.html').read_text(encoding='utf-8')
    assert 'currency:f.currency_candidate||f.currency||' in html
    assert 'foreign_amount:f.foreign_amount_candidate' in html
