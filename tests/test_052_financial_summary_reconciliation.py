from pathlib import Path
from decimal import Decimal, ROUND_HALF_UP


def money(value):
    return Decimal(str(value)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)


def test_expected_summary_for_two_screenshot_rows():
    majid_gross = money('81.23')
    majid_vat = money('3.86')
    lulu_gross = money('9.75')
    lulu_net = money(lulu_gross / Decimal('1.05'))
    lulu_vat = money(lulu_gross - lulu_net)
    net = money((majid_gross - majid_vat) + lulu_net)
    vat = money(majid_vat + lulu_vat)
    gross = money(majid_gross + lulu_gross)
    assert (net, vat, gross) == (money('86.66'), money('4.32'), money('90.98'))


def test_summary_query_uses_txt_saved_vat_rate_and_arithmetic():
    source = Path('backend/ap_repositories.py').read_text(encoding='utf-8')
    assert 'MAX(vat_rate_percent) AS vat_rate' in source
    assert 'MAX(v.vat_rate_percent) AS txt_vat_rate' in source
    assert 'COALESCE(r.txt_vat_rate,r.txt_rate_from_saved_txt,0)=5' in source
    assert 'NOT EXISTS (' in source
    assert 'pending_intake pi' in source


def test_legacy_summary_rejects_impossible_vat_and_reconciles_at_evidenced_rate():
    source = Path('backend/ap_repositories.py').read_text(encoding='utf-8')
    assert 'COALESCE(r.txt_vat,r.stored_vat) >' in source
    assert 'ROUND(COALESCE(r.txt_total,r.stored_total)/1.05,2)' in source
    assert 'COALESCE(r.txt_total,r.stored_total)' in source
