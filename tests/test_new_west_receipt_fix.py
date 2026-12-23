import importlib.util
import unittest
from pathlib import Path
from datetime import date

ROOT = Path(__file__).resolve().parents[1]

def load(name, rel):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod

PROCESSOR = load("processor_122", "backend/ap_document_processor.py")
ACCOUNTING = load("accounting_122", "backend/ap_accounting_exports.py")

RECEIPT_TXT = 'NEW WEST ZONE SUPERMARKET (LLC)\nDubai, UAE\nTELING, :04 3966995, FAX NO. :04 3968843 =\nTRN NO.: 100311953200003\nTAX INVOICE /ay all plas\nAnv# :012307583 T#:1 Cshr- WE\nDate 11/11/2026 Time 24:30\n; escription Qty Amount\nCHIPS CHILLI FL 1 2.50\nDIET SOOM. 1 3.50\nHICKEN VIENNA SA 1 11.50\nESTZONE PLAIN SHOPI 1 0.25\nie 4 Bill Amount 17.75\nCASH 20.00\nAmount to return, 2.25\nT% Taxable Amt � VAT Total\n16.90 0.85 17.75\n'

class NewWestReceiptTXTTests(unittest.TestCase):
    def test_fields_are_extracted_from_saved_txt_content(self):
        f = PROCESSOR.extract_invoice_fields(RECEIPT_TXT)
        self.assertEqual(f["supplier_name_candidate"], "NEW WEST ZONE SUPERMARKET (LLC)")
        self.assertEqual(f["supplier_trn_candidate"], "100311953200003")
        self.assertEqual(f["invoice_number_candidate"], "012307583")
        self.assertEqual(f["invoice_date_candidate"], "11/11/2026")
        self.assertEqual(f["net_amount_candidate"], 16.90)
        self.assertEqual(f["vat_amount_candidate"], 0.85)
        self.assertEqual(f["total_amount_candidate"], 17.75)
        self.assertEqual(f["payment_method_text_candidate"], "CASH")
        self.assertEqual(f["currency_candidate"], "AED")

    def test_ocr_invoice_label_variants(self):
        for label in ("Inv#", "Any#", "Anv#"):
            with self.subTest(label=label):
                fields = PROCESSOR.extract_invoice_fields(
                    f"NEW WEST ZONE SUPERMARKET (LLC)\n{label} :012307583\nDate 11/11/2026"
                )
                self.assertEqual(fields["invoice_number_candidate"], "012307583")

    def test_receipt_summary_not_bill_amount_only(self):
        f = PROCESSOR.extract_invoice_fields(RECEIPT_TXT)
        self.assertAlmostEqual(f["net_amount_candidate"] + f["vat_amount_candidate"], f["total_amount_candidate"], places=2)

    def test_postgres_persistence_updates_matching_dashboard_invoice_by_hash(self):
        class FakeConn:
            def __init__(self): self.calls=[]
            def execute(self, query, params=None):
                self.calls.append((query, params))
                return self
        conn=FakeConn()
        result={"fields": PROCESSOR.extract_invoice_fields(RECEIPT_TXT), "items":[]}
        ACCOUNTING.persist_extracted_accounting(conn, "00000000-0000-0000-0000-000000000001",
                                                 None, "new-west-zone.jpg", result)
        update_calls=[(q,p) for q,p in conn.calls if "UPDATE public.AP_INVOICE_SUMMARY AS s" in q]
        self.assertEqual(len(update_calls),1)
        q,params=update_calls[0]
        self.assertIn("s.file_sha256",q)
        self.assertIn("AP_UPLOAD_INTAKE_QUEUE",q)
        self.assertEqual(params[0], date(2026,11,11))
        self.assertEqual(params[3], "NEW WEST ZONE SUPERMARKET (LLC)")
        self.assertEqual(params[4], "012307583")
        self.assertEqual(params[5], "AED")
        self.assertEqual(float(params[7]), 16.9)
        self.assertEqual(float(params[8]), 0.85)
        self.assertEqual(float(params[9]), 17.75)

if __name__ == "__main__":
    unittest.main()
