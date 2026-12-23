import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
P = ROOT / "backend" / "ap_document_processor.py"
spec = importlib.util.spec_from_file_location("ap_processor_119", P)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)

SAMPLE = 'Majid Al Futtaim Hypermarkets LLC\nﻣﺎﺟﺪ ﺍﻟﻔﻄﻴﻢ ﻫﺎﻳﺒﺮ ﻣﺎﺭﻛﺘﺲ ﺵ .ﺫ.ﻡ.ﻡ\nCity Center Deira, Office No.5, PO BOX 22797, Dubai, UAE\nTRN 100025416700003\nTax Invoice\nInvoice No.\n: 6006201104842611232231\nInvoice Date\n: 23-Nov-2026\nCUSTOMER INFORMATION\nVictor Malapitan\nSTORE INFORMATION\nBurjuman\nBurjuman Shopping Mall\n30712 Dubai, U.A.E.\nDescription\nQty\nUnit Price Incl VAT\nUnit Price Excl. VAT\nTotal Price Excl VAT\nVAT Rate %\nVAT Amount\nTot Price Incl VAT\nPRIME MORT BEEF SP\nBarcode: 000002161284\n0.172\n31.51\n30.01\n5.16\n5.00\n0.26\n5.42\nMANDARINE NADORCOT\nBarcode: 000002143750\n0.384\n10.89\n10.37\n3.98\n5.00\n0.20\n4.18\nSUNNY COOKING OIL\nBarcode: 629100305767\n1.0\n9.29\n8.85\n8.85\n5.00\n0.44\n9.29\nPLAST SHOPPING BAG\nBarcode: 206263019469\n1.0\n0.25\n0.24\n0.24\n5.00\n0.01\n0.25\nTotal Amount Incl. VAT AED 19.14\nTotal Amount Incl. VAT: AED Nineteen and Fourteen Fils\nVAT %\nAmount Excl. VAT\nVAT Amount\n5 %\n18.23\n0.91\nPayment Type\n: 01-Cash\nAmount\n: AED 19.14\nPage 1 of 2\n'

class LabelledTxtExtractionTests(unittest.TestCase):
    def test_full_carrefour_txt_fields(self):
        fields = m.extract_invoice_fields(SAMPLE)
        self.assertEqual(fields["supplier_name_candidate"], "Majid Al Futtaim Hypermarkets LLC")
        self.assertEqual(fields["invoice_number_candidate"], "6006201104842611232231")
        self.assertEqual(fields["invoice_date_candidate"], "23-Nov-2026")
        self.assertEqual(fields["net_amount_candidate"], 18.23)
        self.assertEqual(fields["vat_amount_candidate"], 0.91)
        self.assertEqual(fields["total_amount_candidate"], 19.14)
        self.assertEqual(fields["payment_type_candidate"], "01-Cash")
        self.assertTrue(fields["invoice_identity_valid"])
        self.assertEqual(fields["financial_validation_status"], "BALANCED")

    def test_invoice_date_wins_over_order_date(self):
        text = "Order Date : 01-Nov-2026\nInvoice Date : 23-Nov-2026"
        fields = m.extract_invoice_fields(text)
        self.assertEqual(fields["invoice_date_candidate"], "23-Nov-2026")

    def test_label_on_separate_line(self):
        text = "Invoice No.\n: 6006201104842611232231\nInvoice Date\n: 23-Nov-2026"
        fields = m.extract_invoice_fields(text)
        self.assertEqual(fields["invoice_number_candidate"], "6006201104842611232231")
        self.assertEqual(fields["invoice_date_candidate"], "23-Nov-2026")

    def test_invalid_order_label_not_invoice_number(self):
        fields = m.extract_invoice_fields("Order\nInvoice Date : 23-Nov-2026")
        self.assertIsNone(fields["invoice_number_candidate"])

    def test_575_dpi_unchanged(self):
        s = P.read_text(encoding="utf-8")
        self.assertIn("get_pixmap(dpi=575", s)
        self.assertEqual(s.count("--dpi 575"), 2)
        self.assertNotIn("dpi=480", s)
        self.assertNotIn("--dpi 480", s)

if __name__ == "__main__":
    unittest.main()
