import unittest
from datetime import date
from pathlib import Path

from backend.ap_document_processor import extract_invoice_fields, _detect_invoice_currency
from backend.ap_accounting_exports import persist_extracted_accounting

ROOT = Path(__file__).resolve().parents[1]
RECEIPT = '''NEW WEST ZONE SUPERMARKET (LLC)
Dubai, UAE
TRN NO.: 100311953200003
TAX INVOICE
Anv# :012307583
Date :11/11/2026
Bill Amount 17.75
CASH 20.00
T% Taxable Amt VAT Total
16.90 0.85 17.75
'''

class FakeConn:
    def __init__(self): self.calls=[]
    def execute(self, query, params=None):
        self.calls.append((query, params)); return self
    def fetchall(self): return []

class Sequence181TXTPostgresTests(unittest.TestCase):
    def test_new_west_fields_are_parsed_from_saved_txt_content(self):
        f=extract_invoice_fields(RECEIPT)
        self.assertEqual(f['invoice_date_candidate'],'11/11/2026')
        self.assertEqual(f['transaction_date_candidate'],'11/11/2026')
        self.assertEqual(f['supplier_trn_candidate'],'100311953200003')
        self.assertEqual(f['invoice_number_candidate'],'012307583')
        self.assertEqual(f['currency_candidate'],'AED')
        self.assertEqual(f['net_amount_candidate'],16.90)
        self.assertEqual(f['vat_amount_candidate'],0.85)
        self.assertEqual(f['total_amount_candidate'],17.75)

    def test_explicit_foreign_currency_on_total_is_preserved(self):
        self.assertEqual(_detect_invoice_currency('Dubai, UAE\nGrand Total GBP 10.00'),'GBP')
        self.assertEqual(_detect_invoice_currency('New West Zone\nDubai, UAE\nGrand Total 10.00'),'AED')

    def test_extracted_txt_fields_sync_missing_registered_summary_fields_by_hash(self):
        conn=FakeConn(); fields=extract_invoice_fields(RECEIPT)
        persist_extracted_accounting(conn,'00000000-0000-0000-0000-000000000001',None,'new-west.jpg',{'fields':fields,'items':[]})
        q,p=next((q,p) for q,p in conn.calls if 'UPDATE public.AP_INVOICE_SUMMARY AS s' in q)
        self.assertIn('s.file_sha256=q.file_sha256',q)
        self.assertEqual(p[0],date(2026,11,11))
        self.assertEqual(p[3],'NEW WEST ZONE SUPERMARKET (LLC)')
        self.assertEqual(p[4],'012307583')
        self.assertEqual(p[5],'AED')
        self.assertIn('s.supplier_trn=%s AND s.invoice_number=%s',q)

    def test_recent_invoice_and_file_register_queries_use_txt_accounting_date(self):
        recent_sql=(ROOT/'backend'/'ap_repositories.py').read_text(encoding='utf-8')
        register_sql=(ROOT/'backend'/'ap_file_register.py').read_text(encoding='utf-8')
        self.assertIn('txt_source.invoice_date',recent_sql)
        self.assertIn('AP_INVOICE_TOTAL_AMT',recent_sql)
        self.assertIn('q.file_sha256=s.file_sha256',recent_sql)
        self.assertIn("to_date(q.extraction_result->'fields'->>'invoice_date_candidate','DD/MM/YYYY')",recent_sql)
        self.assertIn('totals.invoice_date',register_sql)
        self.assertIn('AP_INVOICE_TOTAL_AMT totals',register_sql)

if __name__=='__main__': unittest.main()
