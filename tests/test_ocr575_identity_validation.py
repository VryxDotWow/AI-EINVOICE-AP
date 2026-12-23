import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROCESSOR_PATH = ROOT / "backend" / "ap_document_processor.py"
spec = importlib.util.spec_from_file_location("ap_document_processor_test", PROCESSOR_PATH)
processor = importlib.util.module_from_spec(spec)
spec.loader.exec_module(processor)


class OCR575AndIdentityTests(unittest.TestCase):
    def test_pdf_render_and_all_tesseract_calls_use_575_dpi(self):
        source = PROCESSOR_PATH.read_text(encoding="utf-8")
        self.assertIn("get_pixmap(dpi=575", source)
        self.assertEqual(source.count("--dpi 575"), 2)
        self.assertNotIn("dpi=550", source)
        self.assertNotIn("--dpi 550", source)

    def test_generic_order_label_is_invalid(self):
        self.assertFalse(processor._valid_invoice_number("Order"))

    def test_real_numeric_invoice_identifier_is_valid(self):
        self.assertTrue(processor._valid_invoice_number("6006201104842611223231"))

    def test_missing_invoice_date_is_invalid(self):
        self.assertFalse(processor._valid_invoice_date(None))

    def test_actual_invoice_date_is_valid(self):
        self.assertTrue(processor._valid_invoice_date("23 Nov 2026"))


if __name__ == "__main__":
    unittest.main()
