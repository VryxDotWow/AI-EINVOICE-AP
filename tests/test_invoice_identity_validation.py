import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROCESSOR_PATH = ROOT / "backend" / "ap_document_processor.py"
REPO = (ROOT / "backend" / "ap_repositories.py").read_text(encoding="utf-8")
HTML = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")

spec = importlib.util.spec_from_file_location("ap_document_processor_test", PROCESSOR_PATH)
processor = importlib.util.module_from_spec(spec)
spec.loader.exec_module(processor)


class InvoiceIdentityValidationTests(unittest.TestCase):
    def test_ocr_pdf_render_and_tesseract_are_locked_to_550_dpi(self):
        source = PROCESSOR_PATH.read_text(encoding="utf-8")
        self.assertIn("get_pixmap(dpi=550", source)
        self.assertGreaterEqual(source.count("--dpi 550"), 2)
        self.assertNotIn("dpi=500", source)
        self.assertNotIn("--dpi 500", source)

    def test_order_is_not_an_invoice_number_and_missing_date_requires_review(self):
        text = """MAJID AL FUTTAIM HYPERMARKETS LLC
Tax Invoice
Invoice No: Order
Total Amount Incl. VAT AED 48.90
VAT Amount AED 2.33
"""
        fields = processor.extract_invoice_fields(text)
        self.assertIsNone(fields["invoice_number_candidate"])
        self.assertIsNone(fields["invoice_date_candidate"])
        self.assertFalse(fields["invoice_identity_valid"])
        self.assertEqual(fields["invoice_identity_validation_status"], "REVIEW_REQUIRED")

    def test_valid_invoice_number_and_date_pass(self):
        text = """MAJID AL FUTTAIM HYPERMARKETS LLC
Tax Invoice
Invoice No: 6006201104842611223231
Invoice Date: 23 Nov 2026
Total Amount Incl. VAT AED 20.05
VAT Amount AED 0.91
Net Amount AED 19.14
"""
        fields = processor.extract_invoice_fields(text)
        self.assertEqual(fields["invoice_number_candidate"], "6006201104842611223231")
        self.assertEqual(fields["invoice_date_candidate"], "23 Nov 2026")
        self.assertTrue(fields["invoice_identity_valid"])

    def test_summary_excludes_invalid_identity_from_intake(self):
        self.assertIn("q.processing_status='PENDING_REVIEW'", REPO)
        self.assertIn("q.extraction_result->'fields'->>'invoice_date_candidate'", REPO)
        self.assertIn("q.extraction_result->'fields'->>'invoice_number_candidate'", REPO)
        self.assertIn("NOT IN ('order','invoice','invoice no'", REPO)

    def test_summary_excludes_invalid_identity_from_registered_rows(self):
        self.assertIn("s.invoice_date IS NOT NULL", REPO)
        self.assertIn("s.invoice_number ~ '[0-9]'", REPO)

    def test_recent_invoice_status_flags_identity_review(self):
        self.assertIn("label:'Identity Review'", HTML)
        self.assertIn("f.invoice_identity_valid===true", HTML)


if __name__ == "__main__":
    unittest.main()
