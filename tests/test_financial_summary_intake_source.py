import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPO = (ROOT / "backend" / "ap_repositories.py").read_text(encoding="utf-8")
HTML = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")


def check_amount(net, vat, total):
    if net is None and vat is not None and total is not None and total >= vat >= 0:
        net = round(total - vat, 2)
    valid = (
        net is not None and vat is not None and total is not None
        and net >= 0 and vat >= 0 and total >= 0 and vat <= total
        and abs(net + vat - total) <= 0.01
    )
    return valid, net


class FinancialSummarySourceTests(unittest.TestCase):
    def test_pending_summary_reads_intake_accounting_tables(self):
        self.assertIn("public.AP_UPLOAD_INTAKE_QUEUE q", REPO)
        self.assertIn("public.AP_INVOICE_TOTAL_AMT t", REPO)
        self.assertIn("public.AP_INPUT_VAT", REPO)

    def test_current_month_uses_upload_timestamp(self):
        self.assertIn("q.uploaded_at >= date_trunc('month', CURRENT_DATE)", REPO)
        self.assertIn("s.uploaded_at >= date_trunc('month', CURRENT_DATE)", REPO)

    def test_pending_frontend_maps_net_candidate(self):
        self.assertIn("subtotal:f.net_amount_candidate", HTML)

    def test_valid_invoices_are_reconciled(self):
        self.assertEqual(check_amount(None, 2.33, 48.90), (True, 46.57))
        self.assertEqual(check_amount(16.90, 0.85, 17.75), (True, 16.90))

    def test_invalid_lulu_amount_is_excluded(self):
        self.assertEqual(check_amount(None, 57.00, 9.75), (False, None))


if __name__ == "__main__":
    unittest.main()
