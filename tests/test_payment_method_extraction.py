import unittest
from backend.ap_document_processor import extract_invoice_fields

class PaymentMethodExtractionTests(unittest.TestCase):
    def classify(self, text):
        fields = extract_invoice_fields(text)
        return (fields["payment_method_text_candidate"],
                fields["payment_category_candidate"],
                fields["payment_status_candidate"])

    def test_cash(self):
        self.assertEqual(self.classify("Payment: CASH"), ("CASH", "Cash", "NOT_VERIFIED"))

    def test_visa_credit(self):
        self.assertEqual(self.classify("Paid in VISA credit"), ("VISA CREDIT", "Credit Card", "NOT_VERIFIED"))

    def test_master_credit(self):
        self.assertEqual(self.classify("MASTER CREDIT"), ("MASTER CREDIT", "Credit Card", "NOT_VERIFIED"))

    def test_visa_debit(self):
        self.assertEqual(self.classify("VISA DEBIT"), ("VISA DEBIT", "Cash in Bank", "NOT_VERIFIED"))

    def test_master_debit(self):
        self.assertEqual(self.classify("MASTER DEBIT"), ("MASTER DEBIT", "Cash in Bank", "NOT_VERIFIED"))

    def test_missing_method_is_unknown(self):
        self.assertEqual(self.classify("Tax Invoice\nSupplier LLC"), (None, "UNKNOWN", "NOT_VERIFIED"))

if __name__ == "__main__":
    unittest.main()
