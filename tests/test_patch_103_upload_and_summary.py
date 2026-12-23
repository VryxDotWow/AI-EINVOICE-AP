import unittest
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
REPO=(ROOT/"backend/ap_repositories.py").read_text(encoding="utf-8")
APP=(ROOT/"backend/ap_app.py").read_text(encoding="utf-8")

class Patch103Tests(unittest.TestCase):
    def test_summary_reads_pending_intake_tables(self):
        self.assertIn("public.AP_UPLOAD_INTAKE_QUEUE q", REPO)
        self.assertIn("public.AP_INVOICE_TOTAL_AMT t", REPO)
        self.assertIn("public.AP_INPUT_VAT", REPO)

    def test_current_month_uses_upload_timestamp(self):
        self.assertIn("q.uploaded_at >= date_trunc('month', CURRENT_DATE)", REPO)
        self.assertIn("s.uploaded_at >= date_trunc('month', CURRENT_DATE)", REPO)

    def test_ocr_numeric_cast_is_guarded(self):
        self.assertIn("regexp_replace(COALESCE(q.extraction_result", REPO)
        self.assertNotIn("NULLIF(q.extraction_result->'fields'->>'net_amount_candidate','')::numeric", REPO)

    def test_all_pending_worker_states_are_considered(self):
        self.assertIn("'PENDING_AGENT','PROCESSING','TEXT_READY','CSV_PROCESSING','PENDING_REVIEW'", REPO)

    def test_upload_filesystem_operations_are_inside_per_file_try(self):
        start=APP.index("for uploaded_file in files:")
        trypos=APP.index("        try:",start)
        writepos=APP.index("temp_target.write_bytes(data)",start)
        self.assertLess(trypos,writepos)

    def test_upload_errors_return_structured_response(self):
        self.assertIn('original selection can be retried', APP)
        self.assertIn('"errors": errors', APP)

if __name__=="__main__":
    unittest.main()
