import csv
from datetime import date
from pathlib import Path
from openpyxl import load_workbook
from backend.ap_document_processor import build_extraction_result
from backend import ap_excel_register as reg
from backend import ap_artifacts as artifacts

ROOT = Path(__file__).resolve().parents[1]
NOISY = ROOT / 'samples' / 'NEW_WEST_ZONE_ACTUAL_OCR_NOISY.txt'


def test_noisy_txt_date_with_ocr_currency_symbol_is_extracted():
    result = build_extraction_result(NOISY.read_text(encoding='utf-8'), 'TXT')
    fields = result['fields']
    assert fields['invoice_date_candidate'] == '11/11/2026'
    assert fields['transaction_date_candidate'] == '11/11/2026'
    assert fields['currency_candidate'] == 'AED'


def test_header_csv_contains_both_dates(tmp_path, monkeypatch):
    monkeypatch.setattr(artifacts, 'TEXT_DIR', tmp_path / 'txt')
    monkeypatch.setattr(artifacts, 'CSV_DIR', tmp_path / 'csv')
    (tmp_path / 'txt').mkdir(parents=True)
    (tmp_path / 'csv').mkdir(parents=True)
    result = build_extraction_result(NOISY.read_text(encoding='utf-8'), 'TXT')
    paths = artifacts.write_extraction_artifacts('00000000-0000-0000-0000-000000000184', NOISY.read_text(encoding='utf-8'), result)
    with open(paths['header_csv'], newline='', encoding='utf-8-sig') as f:
        row = next(csv.DictReader(f))
    assert row['invoice_date'] == '2026-11-11'
    assert row['transaction_date'] == '2026-11-11'


def test_operational_excel_has_real_invoice_and_transaction_date(tmp_path, monkeypatch):
    monkeypatch.setattr(reg, 'WORKBOOK_PATH', tmp_path / 'AI_AP_Invoice_Register.xlsx')
    result = build_extraction_result(NOISY.read_text(encoding='utf-8'), 'TXT')
    reg.upsert_pending('intake-184', 'new-west-zone.jpg', '2026-12-03T16:00:00', result['fields'])
    wb = load_workbook(reg.WORKBOOK_PATH, data_only=True)
    ws = wb['Registered Invoices']
    headers = [c.value for c in ws[1]]
    for column in ('Invoice Date', 'Transaction Date'):
        value = ws.cell(2, headers.index(column) + 1).value
        assert value.date() == date(2026, 11, 11)


def test_file_register_and_accounting_workbooks_expose_transaction_date():
    register = (ROOT / 'backend' / 'ap_file_register.py').read_text(encoding='utf-8')
    exports = (ROOT / 'backend' / 'ap_accounting_exports.py').read_text(encoding='utf-8')
    assert 'transaction_date' in register
    assert '"TRANSACTION_DATE"' in exports
    assert 'EXTRACT(MONTH FROM invoice_date)' in exports
    assert 'EXTRACT(YEAR FROM invoice_date)' in exports
