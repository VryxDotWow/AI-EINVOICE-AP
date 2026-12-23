import unittest
from backend.ap_document_processor import build_extraction_result


CREDIT_NOTE_TXT = """Majid Al Futtaim Hypermarkets LLC
TRN 100025416700003
Tax Credit Note
Tax Credit Note No.
Order Date
Tax Credit Note Date
Ref. Inv No.
Reason
: 6006280000062605251539
: 25-May-2026
: 25-May-2026
: 6006200104142605251535
: Customer Request
Total Amount Incl. VAT AED -33.00
Total Refund EXCL. VAT 31.43
VAT %
Amount Excl. VAT
VAT Amount
5 %
-31.43
-1.57
"""


class CreditNoteParserTests(unittest.TestCase):
    def test_extracts_credit_note_identity_and_original_invoice(self):
        fields = build_extraction_result(CREDIT_NOTE_TXT, "TXT")["fields"]
        self.assertEqual(fields["document_type_candidate"], "TAX_CREDIT_NOTE")
        self.assertEqual(fields["invoice_number_candidate"], "6006280000062605251539")
        self.assertEqual(fields["additional_reference_number_candidate"], "6006200104142605251535")
        self.assertEqual(fields["invoice_date_candidate"], "25-May-2026")

    def test_extracts_positive_refund_values(self):
        fields = build_extraction_result(CREDIT_NOTE_TXT, "TXT")["fields"]
        self.assertEqual(fields["net_amount_candidate"], 31.43)
        self.assertEqual(fields["vat_amount_candidate"], 1.57)
        self.assertEqual(fields["total_amount_candidate"], 33.00)

    def test_normal_invoice_regression(self):
        normal = """Sample Supplier
Invoice No.: INV-10025
Invoice Date: 02/12/2026
Grand Total AED 105.00
VAT Amount: AED 5.00
"""
        fields = build_extraction_result(normal, "TXT")["fields"]
        self.assertEqual(fields["invoice_number_candidate"], "INV-10025")
        self.assertEqual(fields["total_amount_candidate"], 105.00)
        self.assertNotEqual(fields["document_type_candidate"], "TAX_CREDIT_NOTE")


if __name__ == "__main__":
    unittest.main()
