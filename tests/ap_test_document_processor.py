import unittest
from backend.ap_document_processor import extract_invoice_fields, build_extraction_result, extract_invoice_items

class DocumentProcessorTests(unittest.TestCase):
    def test_extracts_basic_invoice_candidates(self):
        text = '''ACME OFFICE SUPPLIES LLC\nTAX INVOICE\nInvoice No: INV-2026-0042\nInvoice Date: 24/11/2026\nTRN: 100123456700003\nSubtotal AED 100.00\nVAT Amount AED 5.00\nGrand Total AED 105.00'''
        fields = extract_invoice_fields(text)
        self.assertEqual(fields['supplier_name_candidate'], 'ACME OFFICE SUPPLIES LLC')
        self.assertEqual(fields['invoice_number_candidate'], 'INV-2026-0042')
        self.assertEqual(fields['invoice_date_candidate'], '24/11/2026')
        self.assertEqual(fields['supplier_trn_candidate'], '100123456700003')
        self.assertEqual(fields['total_amount_candidate'], 105.0)
        self.assertEqual(fields['vat_amount_candidate'], 5.0)


    def test_extracts_carrefour_split_label_and_vat_summary_layout(self):
        # Representative text-layer layout from the uploaded two-page Carrefour PDF.
        text = """Majid Al Futtaim Hypermarkets LLC
TRN 100025416700003
Tax Invoice
Invoice No.
Invoice Date
: 6006201104842611232231
: 23-Nov-2026
Total Amount Incl. VAT AED 19.14
VAT %
Amount Excl. VAT
VAT Amount
5 %
18.23
0.91
"""
        fields = extract_invoice_fields(text)
        self.assertEqual(fields['supplier_name_candidate'], 'Majid Al Futtaim Hypermarkets LLC')
        self.assertEqual(fields['supplier_trn_candidate'], '100025416700003')
        self.assertEqual(fields['invoice_number_candidate'], '6006201104842611232231')
        self.assertEqual(fields['invoice_date_candidate'], '23-Nov-2026')
        self.assertEqual(fields['total_amount_candidate'], 19.14)
        self.assertEqual(fields['vat_amount_candidate'], 0.91)
        self.assertEqual(fields['net_amount_candidate'], 18.23)
        self.assertEqual(fields['transaction_date_candidate'], '23-Nov-2026')

    def test_extracts_vat_summary_when_values_are_on_separate_lines(self):
        text = "VAT %\nAmount Excl. VAT\nVAT Amount\n5 %\n18.23\n0.91"
        fields = extract_invoice_fields(text)
        self.assertEqual(fields['vat_amount_candidate'], 0.91)


    def test_extracts_carrefour_line_items(self):
        text = """PRIME MORT BEEF SP
مورتاديل بقري
Barcode: 000002161284
0.172
31.51
30.01
5.16
5.00
0.26
5.42
MANDARINE NADORCOT
Barcode: 000002143750
0.384
10.89
10.37
3.98
5.00
0.20
4.18
"""
        items = extract_invoice_items(text)
        self.assertEqual(len(items), 2)
        self.assertEqual(items[0]['description'], 'PRIME MORT BEEF SP')
        self.assertEqual(items[0]['vat_amount'], 0.26)
        self.assertEqual(items[1]['line_total_incl_vat'], 4.18)


    def test_extracts_carrefour_real_pdf_text_with_broken_glyph_labels(self):
        # Matches the PDF text layer: missing glyphs in labels and stacked values.
        text = """Majid Al Fu aim Hypermarke s LLC
TRN 100025416700003
Tax Invoice
Invoice No.
Invoice Da e
: 6006201104842611232231
: 23-Nov-2026
Descrip ion
PRIME MORT BEEF SP
Barcode: 000002161284
0.172
31.51
30.01
5.16
5.00
0.26
5.42
MANDARINE NADORCOT
Barcode: 000002143750
0.384
10.89
10.37
3.98
5.00
0.20
4.18
SUNNY COOKING OIL
Barcode: 629100305767
1.0
9.29
8.85
8.85
5.00
0.44
9.29
PLAST SHOPPING BAG
Barcode: 206263019469
1.0
0.25
0.24
0.24
5.00
0.01
0.25
To al Amoun Incl. VAT AED 19.14
VAT %
Amoun Excl. VAT
VAT Amoun
5 %
18.23
0.91
"""
        result = build_extraction_result(text, "PDF_TEXT")
        fields = result["fields"]
        self.assertEqual(fields["supplier_trn_candidate"], "100025416700003")
        self.assertEqual(fields["invoice_number_candidate"], "6006201104842611232231")
        self.assertEqual(fields["invoice_date_candidate"], "23-Nov-2026")
        self.assertEqual(fields["net_amount_candidate"], 18.23)
        self.assertEqual(fields["vat_rate_percent_candidate"], 5.0)
        self.assertEqual(fields["vat_amount_candidate"], 0.91)
        self.assertEqual(fields["total_amount_candidate"], 19.14)
        self.assertEqual(len(result["items"]), 4)
        self.assertAlmostEqual(sum(x["line_net_amount"] for x in result["items"]), 18.23, places=2)
        self.assertAlmostEqual(sum(x["vat_amount"] for x in result["items"]), 0.91, places=2)
        self.assertAlmostEqual(sum(x["line_total_incl_vat"] for x in result["items"]), 19.14, places=2)

    def test_extracts_sample_invoice_1006_supplier_and_stacked_totals(self):
        text = """INV24.AE
INVOICE SOFTWARE
TAX INVOICE # 1006
Invoice Date
1-Jul-2026
Due Date
25-Dec-2026
Currency
AED
BILL TO — CLIENT
VRYX DOT WOW COMPANY
Address: Al Karama
TRN: 343334343
SUPPLIER
ABC COMPANY
Address: Al Karama
TRN: 323432455
INVOICE DETAILS
Description
Qty
Unit Price (AED)
Subtotal (AED)
VAT
Products / Services
1
6,000.00
6,000.00
300.00 (5%)
SIX THOUSAND THREE HUNDRED AED ONLY
Subtotal
AED 6,000.00
VAT (5%)
AED 300.00
TOTAL
AED 6,300.00
PAYMENT INFORMATION
Bank
ADCB Bank
SWIFT
ADCB333390
Bank Account No.
90909999
Alternative Payment Method
Cash
Payment Terms
0 days
"""
        fields = extract_invoice_fields(text)
        self.assertEqual(fields["supplier_name_candidate"], "ABC COMPANY")
        self.assertEqual(fields["supplier_trn_candidate"], "323432455")
        self.assertEqual(fields["invoice_number_candidate"], "1006")
        self.assertEqual(fields["invoice_date_candidate"], "1-Jul-2026")
        self.assertEqual(fields["currency_candidate"], "AED")
        self.assertEqual(fields["net_amount_candidate"], 6000.0)
        self.assertEqual(fields["vat_amount_candidate"], 300.0)
        self.assertEqual(fields["vat_rate_percent_candidate"], 5.0)
        self.assertEqual(fields["total_amount_candidate"], 6300.0)
        self.assertEqual(fields["payment_category_candidate"], "Cash")
        self.assertEqual(fields["payment_status_candidate"], "NOT_VERIFIED")


    def test_writes_txt_and_two_csv_artifacts(self):
        import csv
        from pathlib import Path
        from uuid import uuid4
        from backend.ap_artifacts import write_extraction_artifacts, artifact_paths
        intake_id = str(uuid4())
        text = "Supplier\nInvoice No: INV-1"
        result = {"method": "PDF_TEXT", "fields": {
            "supplier_name_candidate": "ACME", "invoice_number_candidate": "INV-1",
            "invoice_date_candidate": "2026-11-24", "transaction_date_candidate": "2026-11-24",
            "currency_candidate": "AED", "net_amount_candidate": 100.0,
            "vat_amount_candidate": 5.0, "total_amount_candidate": 105.0,
            "supplier_trn_candidate": "100123456700003",
        }, "items": [{"line_number": 1, "description": "Paper", "quantity": 2,
                      "unit_price_incl_vat": 52.5, "unit_price_excl_vat": 50.0,
                      "line_net_amount": 100.0, "vat_rate_percent": 5.0,
                      "vat_amount": 5.0, "line_total_incl_vat": 105.0, "raw_line": "sample"}]}
        paths = write_extraction_artifacts(intake_id, text, result)
        try:
            self.assertEqual(Path(paths['text']).read_text(encoding='utf-8'), text)
            with open(paths['header_csv'], encoding='utf-8-sig', newline='') as handle:
                header = next(csv.DictReader(handle))
            self.assertEqual(header['total_amount'], '105.0')
            with open(paths['items_csv'], encoding='utf-8-sig', newline='') as handle:
                item = next(csv.DictReader(handle))
            self.assertEqual(item['description'], 'Paper')
        finally:
            for path in paths.values():
                Path(path).unlink(missing_ok=True)

    def test_never_marks_extraction_as_approved(self):
        result = build_extraction_result('Supplier\nInvoice No: A-100', 'PDF_TEXT')
        self.assertTrue(result['review_required'])
        self.assertIn('No GL', ' '.join(result['limitations']))

    def test_missing_fields_remain_none(self):
        fields = extract_invoice_fields('Some unstructured text only')
        self.assertIsNone(fields['invoice_number_candidate'])
        self.assertIsNone(fields['total_amount_candidate'])

if __name__ == '__main__':
    unittest.main()
