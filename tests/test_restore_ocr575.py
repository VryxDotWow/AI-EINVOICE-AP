import importlib.util
import unittest
from pathlib import Path
P = Path(__file__).resolve().parents[1] / "backend" / "ap_document_processor.py"
spec = importlib.util.spec_from_file_location("ap_proc", P)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
class Tests(unittest.TestCase):
    def test_575(self):
        s = P.read_text(encoding="utf-8")
        self.assertIn("get_pixmap(dpi=575", s)
        self.assertEqual(s.count("--dpi 575"), 2)
        self.assertNotIn("dpi=480", s)
        self.assertNotIn("--dpi 480", s)
    def test_order_invalid(self):
        self.assertFalse(m._valid_invoice_number("Order"))
    def test_number_valid(self):
        self.assertTrue(m._valid_invoice_number("6006201104842611223231"))
    def test_missing_date_invalid(self):
        self.assertFalse(m._valid_invoice_date(None))
    def test_date_valid(self):
        self.assertTrue(m._valid_invoice_date("23 Nov 2026"))
if __name__ == "__main__":
    unittest.main()
