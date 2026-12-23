import unittest
from backend.ap_document_processor import extract_invoice_fields

class ContextualPaymentTests(unittest.TestCase):
    def fields(self, text): return extract_invoice_fields(text)

    def test_cash_tender_change_reconciles(self):
        f = self.fields("TAX INVOICE\nBill Amount AED 17.75\nCASH 20.00\nAmount to return 2.25")
        self.assertEqual(f["payment_method_text_candidate"], "CASH")
        self.assertEqual(f["payment_category_candidate"], "Cash")
        self.assertEqual(f["payment_status_candidate"], "PAID_INDICATED")
        self.assertEqual(f["total_amount_candidate"], 17.75)
        self.assertEqual(f["cash_tendered_candidate"], 20.00)
        self.assertEqual(f["change_returned_candidate"], 2.25)

    def test_cash_without_change_not_settled(self):
        f = self.fields("Invoice\nPayment CASH")
        self.assertEqual(f["payment_method_text_candidate"], "CASH")
        self.assertEqual(f["payment_status_candidate"], "NOT_VERIFIED")

    def test_conflicting_cash_noncash_routes_review(self):
        f = self.fields("Receipt\nCASH NON-CASH")
        self.assertTrue(f["payment_review_required"])
        self.assertEqual(f["payment_method_text_candidate"], "CONFLICTING PAYMENT EVIDENCE")

    def test_noncash_amex(self):
        f = self.fields("Receipt\nNON-CASH AMERICAN EXPRESS")
        self.assertEqual((f["payment_method_text_candidate"], f["payment_category_candidate"]),
                         ("AMERICAN EXPRESS", "Credit Card"))

    def test_noncash_visa(self):
        f = self.fields("Receipt\nNON-CASH VISA")
        self.assertEqual((f["payment_method_text_candidate"], f["payment_category_candidate"]),
                         ("VISA", "Credit Card"))

    def test_noncash_unknown_brand_review(self):
        f = self.fields("Receipt\nNON-CASH")
        self.assertEqual(f["payment_method_text_candidate"], "CARD – BRAND UNKNOWN")
        self.assertTrue(f["payment_review_required"])

    def test_visa_debit(self):
        f = self.fields("Invoice\nVISA DEBIT")
        self.assertEqual(f["payment_category_candidate"], "Cash in Bank")

if __name__ == "__main__":
    unittest.main()
