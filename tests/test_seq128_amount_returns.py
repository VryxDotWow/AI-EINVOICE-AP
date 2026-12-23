import pathlib, re, unittest
ROOT = pathlib.Path(__file__).resolve().parents[1]
APP = (ROOT / 'backend' / 'ap_app.py').read_text(encoding='utf8')
SQL = (ROOT / 'repairs' / '128_correct_carrefour_credit_note_vat.sql').read_text(encoding='utf8')

class Sequence128Tests(unittest.TestCase):
    def test_positive_aggregate_null_safe(self):
        self.assertIn('WHERE total_amount > 0 AND NOT COALESCE(is_duplicate, FALSE) AND NOT COALESCE(is_rejected, FALSE)', APP)
    def test_negative_returns_aggregate_null_safe(self):
        self.assertIn('WHERE total_amount < 0 AND NOT COALESCE(is_duplicate, FALSE) AND NOT COALESCE(is_rejected, FALSE)', APP)
        self.assertIn('ABS(SUM(total_amount)', APP)
    def test_deleted_documents_excluded(self):
        self.assertIn("WHERE COALESCE(deleted_flag, 'N') <> 'X'", APP)
    def test_exact_credit_note_target(self):
        self.assertIn("invoice_number = '6006280000062605251539'", SQL)
        self.assertIn("supplier_name = 'Majid Al Futtaim Hypermarkets LLC'", SQL)
        self.assertIn('total_amount = -33.00', SQL)
    def test_vat_and_net_corrected_without_changing_total(self):
        self.assertIn('subtotal = -31.43', SQL)
        self.assertIn('vat_amount = -1.57', SQL)
        self.assertNotIn('total_amount =', SQL.split('WHERE', 1)[0])
    def test_exactly_one_row_guard(self):
        self.assertIn('IF affected <> 1 THEN', SQL)
        self.assertIn('Transaction rolled back', SQL)

if __name__ == '__main__': unittest.main()
