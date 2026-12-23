from datetime import date, datetime, timezone
from openpyxl import load_workbook
from backend.ap_file_register import build_file_register_workbook, COLUMNS, _filters
from io import BytesIO


def test_file_register_filter_normalization():
    f = _filters({'month':'11','year':'2026','approved':'yes','posted':'no','supplier':'Acme'})
    assert f['month'] == '11' and f['year'] == '2026'
    assert f['approved'] == 'YES' and f['posted'] == 'NO'
    assert f['supplier'] == 'Acme'


def test_file_register_workbook_includes_independent_lifecycle_statuses():
    rows=[{'month':'Nov','year':2026,'transaction_date':'2026-11-20','uploaded_at':'2026-12-03T10:00:00+00:00',
           'supplier':'Acme','invoice_number':'INV-1','uploaded_status':'YES','approved_status':'YES',
           'approved_at':'2026-12-03T10:05:00+00:00','posted_status':'NO','posted_at':'','processing_status':'COMPLETED',
           'original_filename':'invoice.pdf','document_type':'TAX_INVOICE','record_id':'abc','original_file_url':'/api/uploads/abc/file'}]
    stream=build_file_register_workbook(rows)
    wb=load_workbook(stream,read_only=True); ws=wb['File Register']
    values=list(ws.values)
    assert list(values[0]) == COLUMNS
    assert values[1][6:11] == ('YES','YES','2026-12-03T10:05:00+00:00','NO',None)
    assert values[1][2] == '2026-11-20'
    assert values[1][1] == 2026
