import csv
import importlib.util
from pathlib import Path
from datetime import date
from openpyxl import load_workbook
from backend.ap_document_processor import build_extraction_result
from backend import ap_excel_register as reg
from backend.ap_artifacts import write_csv_artifacts, artifact_paths

ROOT=Path(__file__).resolve().parents[1]
TXT=ROOT/'samples'/'NEW_WEST_ZONE_INVOICE_012307583.txt'


def test_saved_txt_values_match_expected_invoice():
    result=build_extraction_result(TXT.read_text(encoding='utf-8'),'TXT')
    f=result['fields']
    assert f['supplier_trn_candidate']=='100311953200003'
    assert f['invoice_number_candidate']=='012307583'
    assert f['invoice_date_candidate']=='11/11/2026'
    assert f['transaction_date_candidate']=='11/11/2026'
    assert f['currency_candidate']=='AED'
    assert f['net_amount_candidate']==16.90
    assert f['vat_amount_candidate']==0.85
    assert f['total_amount_candidate']==17.75


def test_csv_header_contains_normalized_transaction_date(tmp_path, monkeypatch):
    from backend import ap_artifacts as artifacts
    monkeypatch.setattr(artifacts,'CSV_DIR',tmp_path)
    monkeypatch.setattr(artifacts,'TEXT_DIR',tmp_path)
    intake='00000000-0000-0000-0000-000000000123'
    result=build_extraction_result(TXT.read_text(encoding='utf-8'),'TXT')
    paths=write_csv_artifacts(intake,result)
    with open(paths['header_csv'],newline='',encoding='utf-8-sig') as handle:
        row=next(csv.DictReader(handle))
    assert row['invoice_date']=='2026-11-11'
    assert row['transaction_date']=='2026-11-11'
    assert row['currency']=='AED'


def test_excel_register_writes_real_date_and_transaction_date(tmp_path, monkeypatch):
    monkeypatch.setattr(reg,'WORKBOOK_PATH',tmp_path/'AI_AP_Invoice_Register.xlsx')
    fields={'invoice_date_candidate':'11/11/2026','transaction_date_candidate':'11/11/2026',
            'supplier_name_candidate':'NEW WEST ZONE SUPERMARKET (LLC)',
            'invoice_number_candidate':'012307583','currency_candidate':'AED'}
    reg.upsert_pending('intake-123','new-west.jpg','2026-12-03T10:00:00',fields)
    wb=load_workbook(reg.WORKBOOK_PATH,data_only=True)
    ws=wb['Registered Invoices']
    headers=[c.value for c in ws[1]]
    assert ws.cell(2,headers.index('Invoice Date')+1).value.date()==date(2026,11,11)
    assert ws.cell(2,headers.index('Transaction Date')+1).value.date()==date(2026,11,11)


def test_recent_sql_has_exact_identity_intake_fallback():
    sql=(ROOT/'backend'/'ap_repositories.py').read_text(encoding='utf-8')
    assert "q.extraction_result->'fields'->>'supplier_trn_candidate'" in sql
    assert "q.extraction_result->'fields'->>'invoice_number_candidate'" in sql
    assert 'q.file_sha256=s.file_sha256' in sql


def test_sql_repair_is_scoped_and_does_not_change_approval_or_posting():
    sql=(ROOT/'sql'/'repairs'/'183_reconcile_new_west_zone_012307583.sql').read_text(encoding='utf-8')
    assert "supplier_trn = '100311953200003'" in sql
    assert "invoice_number = '012307583'" in sql
    assert 'approval_status' not in sql.split('UPDATE public.AP_INVOICE_SUMMARY')[1].split(';')[0]
    assert 'is_posted' not in sql.split('UPDATE public.AP_INVOICE_SUMMARY')[1].split(';')[0]


def test_file_register_sql_parses_day_first_txt_date():
    sql=(ROOT/'backend'/'ap_file_register.py').read_text(encoding='utf-8')
    assert "to_date(q.extraction_result->'fields'->>'transaction_date_candidate','DD/MM/YYYY')" in sql
    assert "to_date(q.extraction_result->'fields'->>'invoice_date_candidate','DD/MM/YYYY')" in sql
