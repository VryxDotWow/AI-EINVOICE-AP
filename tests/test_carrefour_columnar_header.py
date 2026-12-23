import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
P = ROOT / "backend" / "ap_document_processor.py"
spec = importlib.util.spec_from_file_location("ap_processor_120", P)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)

SAMPLE = 'Majid Al Futtaim Hypermarkets LLC\nTRN 100025416700003\nTax Invoice\nInvoice No.\nOrder Date\nInvoice Date\n: 6080500205182412041926\n: 04-Dec-2024\n: 04-Dec-2024\nTotal Amount Incl. VAT AED 48.90\n5 %\n46.57\n2.33\nPayment Type\n: 01-Cash\nAmount\n: AED 48.90\n'

class CarrefourColumnarHeaderTests(unittest.TestCase):
    def test_invoice_identity_and_financial_fields(self):
        f = m.extract_invoice_fields(SAMPLE)
        self.assertEqual(f["invoice_number_candidate"], "6080500205182412041926")
        self.assertEqual(f["invoice_date_candidate"], "04-Dec-2024")
        self.assertEqual(f["supplier_name_candidate"], "Majid Al Futtaim Hypermarkets LLC")
        self.assertEqual(f["net_amount_candidate"], 46.57)
        self.assertEqual(f["vat_amount_candidate"], 2.33)
        self.assertEqual(f["total_amount_candidate"], 48.90)
        self.assertEqual(f["payment_type_candidate"], "01-Cash")
        self.assertTrue(f["invoice_identity_valid"])
        self.assertEqual(f["financial_validation_status"], "BALANCED")

    def test_invoice_date_not_order_date_when_different(self):
        text = SAMPLE.replace(": 04-Dec-2024\\n: 04-Dec-2024", ": 03-Dec-2024\\n: 04-Dec-2024")
        f = m.extract_invoice_fields(text)
        self.assertEqual(f["invoice_date_candidate"], "04-Dec-2024")

    def test_original_575_dpi_preserved(self):
        s = P.read_text(encoding="utf-8")
        self.assertIn("get_pixmap(dpi=575", s)
        self.assertEqual(s.count("--dpi 575"), 2)

if __name__ == "__main__":
    unittest.main()
