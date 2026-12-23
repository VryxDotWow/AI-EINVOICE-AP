import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROCESSOR_PATH = ROOT / "backend" / "ap_document_processor.py"
spec = importlib.util.spec_from_file_location("ap_document_processor_test", PROCESSOR_PATH)
processor = importlib.util.module_from_spec(spec)
spec.loader.exec_module(processor)


class InvoiceIdentityFallbackTests(unittest.TestCase):
    def test_split_invoice_number_and_date_labels_are_extracted(self):
        text = """MAJID AL FUTTAIM HYPERMARKETS LLC
Invoice No
6006201104842611223231
Invoice Date
23 Nov 2026
Total Amount Incl. VAT AED 20.05
VAT Amount AED 0.91
Net Amount AED 19.14
"""
        fields = processor.extract_invoice_fields(text)
        self.assertEqual(fields["invoice_number_candidate"], "6006201104842611223231")
        self.assertEqual(fields["invoice_date_candidate"], "23 Nov 2026")
        self.assertTrue(fields["invoice_identity_valid"])

    def test_order_is_not_accepted_as_invoice_number(self):
        text = """MAJID AL FUTTAIM HYPERMARKETS LLC
Invoice No: Order
Total Amount Incl. VAT AED 48.90
VAT Amount AED 2.33
"""
        fields = processor.extract_invoice_fields(text)
        self.assertIsNone(fields["invoice_number_candidate"])
        self.assertFalse(fields["invoice_identity_valid"])

    def test_missing_invoice_date_stays_invalid(self):
        self.assertFalse(processor._valid_invoice_date(None))

    def test_real_identifier_passes_basic_validation(self):
        self.assertTrue(processor._valid_invoice_number("6006201104842611223231"))

    def test_ocr_remains_at_575_dpi(self):
        source = PROCESSOR_PATH.read_text(encoding="utf-8")
        self.assertIn("get_pixmap(dpi=575", source)
        self.assertEqual(source.count("--dpi 575"), 2)
        self.assertNotIn("dpi=550", source)
        self.assertNotIn("--dpi 550", source)


if __name__ == "__main__":
    unittest.main()
