import importlib.util
import sys
import tempfile
import types
import unittest
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]

class TXTFirstOutputTests(unittest.TestCase):
    def test_upload_accepts_pdf_png_jpg_only(self):
        spec = importlib.util.spec_from_file_location("ap_validation_121", ROOT / "backend" / "validation.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        for filename, mime in [
            ("a.pdf", "application/pdf"),
            ("a.png", "image/png"),
            ("a.jpg", "image/jpeg"),
            ("a.jpeg", "image/jpeg"),
        ]:
            self.assertTrue(module.validate_upload(filename, mime)[0], filename)

    def test_processor_converts_supported_files_to_text_and_keeps_575_dpi(self):
        p = (ROOT / "backend" / "ap_document_processor.py").read_text(encoding="utf-8")
        self.assertIn('if suffix == ".pdf" or mime_type == "application/pdf":', p)
        self.assertIn('if suffix in {".jpg", ".jpeg", ".png"}:', p)
        self.assertIn("get_pixmap(dpi=575", p)
        self.assertEqual(p.count("--dpi 575"), 2)

    def test_worker_reads_saved_txt_then_generates_csv_xlsx_and_sql(self):
        w = (ROOT / "backend" / "ap_worker.py").read_text(encoding="utf-8")
        self.assertIn('txt_path.read_text(encoding="utf-8")', w)
        self.assertLess(w.index('txt_path.read_text(encoding="utf-8")'), w.index("build_extraction_result(text"))
        self.assertIn("write_csv_artifacts(intake_id, result)", w)
        self.assertIn("write_xlsx_artifact(intake_id, result)", w)
        self.assertIn("persist_extracted_accounting(conn, intake_id", w)

    def test_xlsx_created_from_structured_extraction_result(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = types.ModuleType("backend.ap_config")
            cfg.settings = types.SimpleNamespace(DATA_DIR=Path(tmp))
            sys.modules["backend.ap_config"] = cfg
            spec = importlib.util.spec_from_file_location("ap_artifacts_121", ROOT / "backend" / "ap_artifacts.py")
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            uid = str(uuid4())
            result = {
                "method": "TXT",
                "fields": {
                    "supplier_name_candidate": "NEW WEST ZONE SUPERMARKET (LLC)",
                    "invoice_number_candidate": "012307583",
                    "invoice_date_candidate": "11/11/2026",
                    "net_amount_candidate": 16.90,
                    "vat_amount_candidate": 0.85,
                    "total_amount_candidate": 17.75,
                    "payment_type_candidate": "CASH",
                },
                "items": [{"line_number": 1, "description": "OMAN CHIPS CHILLI FL", "quantity": 1, "line_total_incl_vat": 2.50}],
            }
            csv_paths = module.write_csv_artifacts(uid, result)
            self.assertTrue(Path(csv_paths["header_csv"]).is_file())
            self.assertTrue(Path(csv_paths["items_csv"]).is_file())
            path = Path(module.write_xlsx_artifact(uid, result))
            self.assertTrue(path.is_file())
            from openpyxl import load_workbook
            wb = load_workbook(path, data_only=True)
            self.assertEqual(wb["INVOICE"]["B8"].value, "11/11/2026")
            self.assertEqual(wb["ITEMS"]["B2"].value, "OMAN CHIPS CHILLI FL")
            self.assertEqual(wb["INVOICE"]["B14"].value, "CASH")

if __name__ == "__main__":
    unittest.main()
